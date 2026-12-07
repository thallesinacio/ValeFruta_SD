"""Cria ou atualiza o superusuário com a senha da variável de ambiente.

    DJANGO_ADMIN_PASSWORD=... python manage.py definir_admin

Roda no entrypoint.sh do Docker, depois da carga inicial: assim a senha de
desenvolvimento (admin123) nunca vale no servidor. Sem a variável, não faz nada.
Variáveis opcionais: DJANGO_ADMIN_USER (padrão "admin") e DJANGO_ADMIN_EMAIL.
"""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Cria ou atualiza o superusuário a partir de DJANGO_ADMIN_PASSWORD."

    def handle(self, *args, **opcoes):
        senha = os.environ.get("DJANGO_ADMIN_PASSWORD")
        if not senha:
            self.stdout.write("DJANGO_ADMIN_PASSWORD não definida: senha do admin mantida.")
            return
        usuario = os.environ.get("DJANGO_ADMIN_USER", "admin")
        email = os.environ.get("DJANGO_ADMIN_EMAIL", "admin@valefruta.local")

        admin, criado = get_user_model().objects.get_or_create(
            username=usuario, defaults={"email": email, "first_name": "Administrador"})
        admin.is_staff = admin.is_superuser = admin.is_active = True
        admin.set_password(senha)
        admin.save()
        acao = "criado" if criado else "atualizado"
        self.stdout.write(self.style.SUCCESS(f"Superusuário '{usuario}' {acao} com a senha da variável de ambiente."))
