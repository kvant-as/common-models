"""Миграции общей схемы core. Команды: flask core-db ..."""
from common_models.migrating import run_env

run_env('core')
