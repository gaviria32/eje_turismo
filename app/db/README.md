# Módulo `db` (`Persistence`)

## Responsabilidad
Gestiona la conexión asíncrona a PostgreSQL 16 con SQLAlchemy 2.x (`asyncpg`), la creación de sesiones por request en FastAPI, la verificación de conectividad para `/health` y la base declarativa para migraciones con Alembic.

> Fase 1: solo infraestructura de conexión y migración inicial vacía. Sin tablas de dominio (Fase 2).

## Interfaz pública
- `Base`: clase base declarativa SQLAlchemy 2.x.
- `create_db_engine(database_url)`, `create_session_factory(engine)`
- `get_db_session(request)`: dependencia FastAPI con sesión async por request.
- `check_db_connection(engine)`: verificación de salud (`SELECT 1`).
