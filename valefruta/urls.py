from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import RedirectView

admin.site.site_header = "ValeFruta | Administração"
admin.site.site_title = "ValeFruta Admin"
admin.site.index_title = "Painel de gestão da vitrine de produtores"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="lista_lotes", permanent=False)),
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),

    # Recuperação de senha por e-mail. Os templates ficam em "contas/" porque o
    # app admin (que vem antes no INSTALLED_APPS) já tem os seus em "registration/".
    path("senha/recuperar/", auth_views.PasswordResetView.as_view(
        template_name="contas/password_reset_form.html",
        email_template_name="contas/password_reset_email.txt",
        subject_template_name="contas/password_reset_subject.txt",
    ), name="password_reset"),
    path("senha/recuperar/enviado/", auth_views.PasswordResetDoneView.as_view(
        template_name="contas/password_reset_done.html",
    ), name="password_reset_done"),
    path("senha/redefinir/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="contas/password_reset_confirm.html",
    ), name="password_reset_confirm"),
    path("senha/redefinir/concluido/", auth_views.PasswordResetCompleteView.as_view(
        template_name="contas/password_reset_complete.html",
    ), name="password_reset_complete"),
    path("lotes/", include("produtores.urls")),
]
