"""Servicio de dominio UserManagement: usuarios por canal, roles, idioma y prestadores.

Trazabilidad: RF-002, RF-005, RF-010, RNF-001, RNF-002, RNF-009, BR-001, BR-002, BR-013, Fase 4.5.
"""

from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.audit.service import AuditService
from app.core.enums import (
    ActorType,
    AuditEntityType,
    BotChannel,
    OfferType,
    ProviderStatus,
    UserRole,
)
from app.core.exceptions import (
    AlreadyProcessedError,
    DomainError,
    DomainValidationError,
    EntityNotFoundError,
    InvalidTransitionError,
    permission_error,
)
from app.core.state_machines import PROVIDER_TRANSITIONS, validate_transition
from app.users.auth import AuthorizationService
from app.users.models import ProviderProfile, User

_SUPPORTED_LANGUAGES = frozenset({"es", "en"})


class UserManagementProtocol(Protocol):
    """Contrato público para resolución de identidad, roles, idioma y prestadores."""

    async def get_by_telegram_id(
        self,
        telegram_id: int,
        channel: BotChannel = BotChannel.VISITOR,
    ) -> User | None: ...
    async def list_active_admins(self) -> list[User]: ...


class UserService:
    """Lógica de dominio para identidad por `(channel, telegram_id)`, roles y prestadores."""

    def __init__(self, session: AsyncSession, audit: AuditService | None = None) -> None:
        self._session = session
        self._audit = audit or AuditService(session)

    async def get_by_telegram_id(
        self,
        telegram_id: int,
        channel: BotChannel = BotChannel.VISITOR,
    ) -> User | None:
        """Busca un usuario por `(channel, telegram_id)`."""
        result = await self._session.execute(
            select(User)
            .where(User.channel == str(channel), User.telegram_id == telegram_id)
            .options(selectinload(User.provider_profile))
        )
        return result.scalar_one_or_none()

    async def get_user_channels_summary(
        self,
        telegram_id: int,
    ) -> dict[BotChannel, User | None]:
        """Retorna las filas existentes de `telegram_id` indexadas por canal."""
        result = await self._session.execute(
            select(User)
            .where(User.telegram_id == telegram_id)
            .options(selectinload(User.provider_profile))
        )
        rows = result.scalars().all()
        summary: dict[BotChannel, User | None] = {c: None for c in BotChannel}
        for row in rows:
            summary[BotChannel(row.channel)] = row
        return summary

    async def get_or_create_visitor(
        self,
        telegram_id: int,
        public_name: str,
        username: str | None = None,
        channel: BotChannel = BotChannel.VISITOR,
    ) -> User:
        """Obtiene el usuario o lo crea con rol `visitante` en el canal indicado."""
        existing = await self.get_by_telegram_id(telegram_id, channel=channel)
        if existing is not None:
            return existing
        user = User(
            channel=str(channel),
            telegram_id=telegram_id,
            role=UserRole.VISITANTE,
            language=None,
            public_name=public_name,
            username=username,
        )
        self._session.add(user)
        await self._session.flush()
        return user

    async def upsert_telegram_user(
        self,
        telegram_id: int,
        public_name: str,
        username: str | None = None,
        channel: BotChannel = BotChannel.VISITOR,
    ) -> User:
        """Obtiene o crea usuario por `(channel, telegram_id)` sin duplicar."""
        insert_stmt = (
            pg_insert(User)
            .values(
                channel=str(channel),
                telegram_id=telegram_id,
                role=UserRole.VISITANTE,
                language=None,
                public_name=public_name,
                username=username,
            )
            .on_conflict_do_nothing(index_elements=[User.channel, User.telegram_id])
        )
        await self._session.execute(insert_stmt)

        result = await self._session.execute(
            select(User)
            .where(User.channel == str(channel), User.telegram_id == telegram_id)
            .options(selectinload(User.provider_profile))
        )
        user = result.scalar_one()
        if user.public_name != public_name or user.username != username:
            user.public_name = public_name
            user.username = username
            await self._session.flush()
        return user

    async def list_active_admins(self) -> list[User]:
        """Lista las filas activas con rol `admin` en el canal `admin` (Decisión 8)."""
        result = await self._session.execute(
            select(User)
            .where(User.channel == BotChannel.ADMIN, User.role == UserRole.ADMIN)
            .order_by(User.id)
        )
        return list(result.scalars().all())

    async def set_language(
        self,
        telegram_id: int,
        language: str,
        channel: BotChannel = BotChannel.VISITOR,
    ) -> User:
        """Actualiza la preferencia de idioma (`es` o `en`) del usuario en `channel`."""
        if language not in _SUPPORTED_LANGUAGES:
            raise DomainValidationError(f"Idioma no soportado: {language}")
        user = await self.get_by_telegram_id(telegram_id, channel=channel)
        if user is None:
            raise EntityNotFoundError(f"Usuario {telegram_id} no encontrado en canal {channel}")
        user.language = language
        await self._session.flush()
        return user

    async def register_provider(
        self,
        telegram_id: int,
        public_name: str,
        username: str | None,
        company_name: str,
        offer_type: OfferType,
        phone: str,
        email: str,
    ) -> ProviderProfile:
        """Autoinscribe un prestador en estado `pendiente` en el canal `provider`."""
        user = await self.get_by_telegram_id(telegram_id, channel=BotChannel.PROVIDER)
        if user is None:
            user = User(
                channel=BotChannel.PROVIDER,
                telegram_id=telegram_id,
                role=UserRole.PRESTADOR,
                language="es",
                public_name=public_name,
                username=username,
            )
            self._session.add(user)
            await self._session.flush()
        else:
            existing_profile = await self.get_provider_by_user_id(user.id)
            if existing_profile is not None:
                raise DomainValidationError("El usuario ya tiene un perfil de prestador registrado")
            if user.role == UserRole.VISITANTE:
                user.role = UserRole.PRESTADOR

        profile = ProviderProfile(
            user_id=user.id,
            company_name=company_name.strip(),
            offer_type=str(offer_type),
            phone=phone.strip(),
            email=email.strip(),
            status=ProviderStatus.PENDIENTE,
        )
        self._session.add(profile)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.PROVIDER,
            entity_id=profile.id,
            from_state=None,
            to_state=ProviderStatus.PENDIENTE,
            actor_type=ActorType.PRESTADOR,
            actor_id=user.id,
        )
        return profile

    async def get_provider_by_user_id(self, user_id: int) -> ProviderProfile | None:
        """Obtiene el perfil de prestador de un `user_id`."""
        result = await self._session.execute(
            select(ProviderProfile).where(ProviderProfile.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def list_providers(
        self,
        *,
        status: ProviderStatus | None = None,
        page: int = 1,
        page_size: int = 8,
    ) -> tuple[list[ProviderProfile], int]:
        """Lista prestadores paginados con filtro opcional por estado."""
        count_stmt = select(func.count(ProviderProfile.id))
        stmt = select(ProviderProfile).options(selectinload(ProviderProfile.user))
        if status is not None:
            count_stmt = count_stmt.where(ProviderProfile.status == str(status))
            stmt = stmt.where(ProviderProfile.status == str(status))

        total = (await self._session.execute(count_stmt)).scalar_one()
        offset = max(page - 1, 0) * page_size
        result = await self._session.execute(
            stmt.order_by(ProviderProfile.id.desc()).limit(page_size).offset(offset)
        )
        return list(result.scalars().all()), int(total)

    async def get_provider_detail(self, provider_id: int) -> ProviderProfile:
        """Obtiene el detalle de un prestador con su usuario asociado."""
        result = await self._session.execute(
            select(ProviderProfile)
            .where(ProviderProfile.id == provider_id)
            .options(selectinload(ProviderProfile.user))
        )
        profile = result.scalar_one_or_none()
        if profile is None:
            raise EntityNotFoundError(f"Prestador {provider_id} no encontrado")
        return profile

    async def change_provider_status(
        self,
        provider_id: int,
        target_status: ProviderStatus,
        actor_id: int,
        actor_role: UserRole,
        reason: str | None = None,
        expected_from_status: ProviderStatus | None = None,
    ) -> ProviderProfile:
        """Cambia el estado de un prestador con bloqueo FOR UPDATE (solo `admin`)."""
        if actor_role != UserRole.ADMIN:
            raise permission_error("MSG-04")

        result = await self._session.execute(
            select(ProviderProfile)
            .where(ProviderProfile.id == provider_id)
            .options(selectinload(ProviderProfile.user))
            .with_for_update()
        )
        profile = result.scalar_one_or_none()
        if profile is None:
            raise EntityNotFoundError(f"Prestador {provider_id} no encontrado")

        current_status = ProviderStatus(profile.status)
        if expected_from_status is not None and current_status != expected_from_status:
            raise AlreadyProcessedError(current_state=str(current_status))
        if current_status == target_status:
            raise AlreadyProcessedError(current_state=str(current_status))

        try:
            validate_transition(
                PROVIDER_TRANSITIONS,
                current_status,
                target_status,
                ActorType.ADMIN,
            )
        except InvalidTransitionError as exc:
            if expected_from_status is not None:
                raise AlreadyProcessedError(current_state=str(current_status)) from exc
            raise

        profile.status = str(target_status)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.PROVIDER,
            entity_id=profile.id,
            from_state=str(current_status),
            to_state=str(target_status),
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
            reason=reason,
        )
        return profile

    async def assign_role(
        self,
        target_user_id: int,
        new_role: UserRole,
        actor_id: int,
        actor_role: UserRole,
        reason: str | None = None,
    ) -> User:
        """Asigna o revoca rol sobre una fila específica validando canal y último admin."""
        if actor_role != UserRole.ADMIN:
            raise permission_error("MSG-04")

        target_user = await self._session.get(User, target_user_id)
        if target_user is None:
            raise EntityNotFoundError(f"Usuario {target_user_id} no encontrado")

        target_channel = BotChannel(target_user.channel)
        # En canal admin, revocar pasa la fila a visitante (sin acceso admin)
        if not (target_channel == BotChannel.ADMIN and new_role == UserRole.VISITANTE):
            AuthorizationService.validate_channel_role(target_channel, new_role)

        current_role = UserRole(target_user.role)
        if current_role == new_role:
            raise DomainError("El usuario ya tiene asignado ese rol", code="SAME_ROLE")

        if (
            target_channel == BotChannel.ADMIN
            and current_role == UserRole.ADMIN
            and new_role != UserRole.ADMIN
        ):
            admin_count_result = await self._session.execute(
                select(func.count(User.id)).where(
                    User.channel == BotChannel.ADMIN,
                    User.role == UserRole.ADMIN,
                )
            )
            admin_count = admin_count_result.scalar_one()
            if admin_count <= 1:
                raise DomainValidationError(
                    "No se puede revocar al último administrador",
                    code="LAST_ADMIN",
                )

        target_user.role = str(new_role)
        await self._session.flush()

        await self._audit.record(
            entity_type=AuditEntityType.USER,
            entity_id=target_user.id,
            from_state=str(current_role),
            to_state=str(new_role),
            actor_type=ActorType.ADMIN,
            actor_id=actor_id,
            reason=reason,
        )
        return target_user

    async def assign_role_by_telegram_id(
        self,
        target_telegram_id: int,
        target_channel: BotChannel,
        new_role: UserRole,
        actor_id: int,
        actor_role: UserRole,
        reason: str | None = None,
    ) -> tuple[User, ProviderProfile | None]:
        """Asigna o revoca rol sobre la fila del canal destino (Decisión 7)."""
        if actor_role != UserRole.ADMIN:
            raise permission_error("MSG-04")

        if not (target_channel == BotChannel.ADMIN and new_role == UserRole.VISITANTE):
            AuthorizationService.validate_channel_role(target_channel, new_role)

        target_user = await self.get_by_telegram_id(target_telegram_id, channel=target_channel)
        if target_user is None:
            code = (
                "USER_NOT_STARTED_ADMIN"
                if target_channel == BotChannel.ADMIN
                else "USER_NOT_STARTED_PROVIDER"
            )
            raise EntityNotFoundError(
                f"El usuario debe iniciar el bot del canal {target_channel} primero",
                code=code,
            )

        await self.assign_role(
            target_user_id=target_user.id,
            new_role=new_role,
            actor_id=actor_id,
            actor_role=actor_role,
            reason=reason,
        )

        pending_profile: ProviderProfile | None = None
        if target_channel == BotChannel.PROVIDER and new_role == UserRole.PRESTADOR:
            existing_profile = await self.get_provider_by_user_id(target_user.id)
            if existing_profile is None:
                pending_profile = ProviderProfile(
                    user_id=target_user.id,
                    company_name=target_user.public_name,
                    offer_type=None,
                    phone=None,
                    email=None,
                    status=ProviderStatus.PENDIENTE,
                )
                self._session.add(pending_profile)
                await self._session.flush()
                await self._audit.record(
                    entity_type=AuditEntityType.PROVIDER,
                    entity_id=pending_profile.id,
                    from_state=None,
                    to_state=ProviderStatus.PENDIENTE,
                    actor_type=ActorType.ADMIN,
                    actor_id=actor_id,
                    reason=reason,
                )
            else:
                prev_status = existing_profile.status
                if prev_status != ProviderStatus.PENDIENTE:
                    existing_profile.status = ProviderStatus.PENDIENTE
                    await self._session.flush()
                    await self._audit.record(
                        entity_type=AuditEntityType.PROVIDER,
                        entity_id=existing_profile.id,
                        from_state=prev_status,
                        to_state=ProviderStatus.PENDIENTE,
                        actor_type=ActorType.ADMIN,
                        actor_id=actor_id,
                        reason=reason,
                    )
                pending_profile = existing_profile

        return target_user, pending_profile
