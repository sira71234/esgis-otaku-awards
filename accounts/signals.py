from django.contrib import messages
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver


@receiver(user_logged_in)
def promote_voter_with_pending_club_link(sender, request, user, **kwargs):
    """A pending club link upgrades the voter as soon as they sign in."""
    if request is None or user is None:
        return
    # Imported lazily to avoid touching models before apps are ready.
    from .services import apply_club_invite

    promoted = apply_club_invite(request, user)
    if promoted:
        messages.success(
            request,
            "Lien du club activé : ton profil de votant·e interne est maintenant actif.",
            extra_tags="club",
        )
