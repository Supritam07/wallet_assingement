from celery import shared_task
from .services import generate_statement, process_operation

@shared_task(bind=True, autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def execute_operation(self, operation_id):
    return process_operation(operation_id).status

@shared_task(bind=True, autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def execute_statement(self, statement_id):
    return generate_statement(statement_id).status
