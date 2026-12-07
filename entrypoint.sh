#!/bin/sh
# Processo de migração e carga inicial do ValeFruta.
# Roda toda vez que o container "web" sobe (docker compose up).
set -e

echo ">> 1/6 Criando e atualizando as tabelas (migrate)"
python manage.py migrate --noinput

echo ">> 2/6 Juntando os arquivos estáticos (collectstatic)"
python manage.py collectstatic --noinput --verbosity 0

echo ">> 3/6 Carga inicial (só se o banco estiver vazio)"
if python manage.py shell -c "import sys; from produtores.models import Produtor; sys.exit(0 if Produtor.objects.exists() else 1)"; then
    echo "   O banco já tem dados: carga inicial ignorada."
else
    python manage.py loaddata carga_inicial.json
fi

echo ">> 4/6 Senha do administrador (DJANGO_ADMIN_PASSWORD)"
python manage.py definir_admin

echo ">> 5/6 Trazendo os lotes fictícios para a data de hoje"
python manage.py renovar_lotes

echo ">> 6/6 Iniciando o gunicorn na porta 8000"
exec gunicorn valefruta.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-2}" \
    --timeout 60 \
    --access-logfile -
