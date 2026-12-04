from django.apps import AppConfig

class WalletConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "wallet"

    def ready(self):
        from . import signals  # noqa: F401
        from django.db.backends.signals import connection_created

        def enable_sqlite_pragmas(sender, connection, **kwargs):
            if connection.vendor == "sqlite":
                with connection.cursor() as cursor:
                    cursor.execute("PRAGMA journal_mode=WAL")
                    cursor.execute("PRAGMA synchronous=NORMAL")
                    cursor.execute("PRAGMA busy_timeout=30000")

        connection_created.connect(enable_sqlite_pragmas, dispatch_uid="wallet.sqlite_pragmas")
