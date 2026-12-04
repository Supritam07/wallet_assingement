from django.contrib.auth import get_user_model
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone
from .models import TokenSession, UserAudit, Wallet

User = get_user_model()

@receiver(pre_save, sender=User)
def remember_previous_user(sender, instance, **kwargs):
    if instance.pk:
        try:
            instance._old_user_values = sender.objects.get(pk=instance.pk)
        except sender.DoesNotExist:
            instance._old_user_values = None

@receiver(post_save, sender=User)
def audit_user_and_create_wallet(sender, instance, created, **kwargs):
    if created:
        Wallet.objects.get_or_create(user=instance)
        snapshot = {"username": instance.username, "email": instance.email, "is_active": instance.is_active}
        UserAudit.objects.create(user=instance, actor=instance, action="CREATE", snapshot=snapshot, changed_fields=list(snapshot))
    else:
        old = getattr(instance, "_old_user_values", None)
        if old:
            if old.password != instance.password:
                TokenSession.objects.filter(user=instance, revoked_at__isnull=True).update(revoked_at=timezone.now())
            fields = ["username", "email", "first_name", "last_name", "is_active"]
            changed = [field for field in fields if getattr(old, field) != getattr(instance, field)]
            if changed:
                snapshot = {field: getattr(instance, field) for field in fields}
                UserAudit.objects.create(user=instance, actor=None, action="UPDATE", snapshot=snapshot, changed_fields=changed)
