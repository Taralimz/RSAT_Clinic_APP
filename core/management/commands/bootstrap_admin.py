from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Role, Site, User, UserSite
from core.staff import SUPER_ADMIN, issue_temporary_password


class Command(BaseCommand):
    help = "Create the first Super admin and site. Refuses to run a second time."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--site-code", required=True)
        parser.add_argument("--site-name", required=True)

    def handle(self, *args, **options):
        if UserSite.objects.filter(role__code=SUPER_ADMIN).exists():
            raise CommandError("A Super admin already exists")
        with transaction.atomic():
            site = Site.objects.create(code=options["site_code"], name=options["site_name"])
            user = User(username=options["username"])
            password = issue_temporary_password(user)
            UserSite.objects.create(
                user=user, site=site, role=Role.objects.get(code=SUPER_ADMIN)
            )
        self.stdout.write(f"Temporary password (shown once): {password}")
