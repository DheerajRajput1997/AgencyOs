# C:\Users\dharminder.singh\Documents\AgencyOS\core\settings.py

from pathlib import Path
import os
import sys
from django.core.management.utils import get_random_secret_key
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# 🛡️ SECURITY & DIAGNOSTICS: Aggressively locate and load the .env file
ENV_PATH = BASE_DIR / '.env'

if ENV_PATH.exists():
    load_dotenv(ENV_PATH)
    print(f"✅ SUCCESS: Loaded environment variables from {ENV_PATH}")
else:
    print(f"❌ CRITICAL ERROR: Could not find the .env file at {ENV_PATH}")
    print("👉 Please ensure the file is named EXACTLY '.env' and NOT '.env.txt'")

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', get_random_secret_key())
DEBUG = os.environ.get('DJANGO_DEBUG', 'True') == 'True'

# --- NGROK & CLOUDFLARE SECURITY ALLOWANCES ---
ALLOWED_HOSTS = ['10.11.10.71', '127.0.0.1', 'localhost', '.ngrok-free.app', '.ngrok.app', '.ngrok-free.dev', '.trycloudflare.com']
CSRF_TRUSTED_ORIGINS = ['https://*.ngrok-free.app', 'https://*.ngrok.app', 'https://*.ngrok-free.dev', 'https://*.trycloudflare.com']

# 🛡️ SECURITY: Session and Cookie Hardening
if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True

# --- SAAS MULTI-TENANT CONFIG ---
TENANT_MODEL = "core.Client" 
TENANT_DOMAIN_MODEL = "core.Domain"

SHARED_APPS = (
    'django_tenants',
    'core',
    'django.contrib.contenttypes',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.auth',
    'django.contrib.admin',
    'django.contrib.sessions',
)

TENANT_APPS = (
    'django.contrib.contenttypes',
    'django.contrib.auth',
    'django.contrib.admin',
    'django.contrib.sessions',
    'management', 
    'employees', 
    'clients', 
    'billing', 
    'payroll', 
    'finance', 
    'offboarding', 
    'attendance', 
    'contracts', 
    'inventory', 
    'django_extensions', 
    
    # 🚀 GRAND OPERATIONAL SUITE INTEGRATIONS
    # Hardcoded absolute paths to bypass auto-discovery failures
    'communications.apps.CommunicationsConfig',
    'tasks.apps.TasksConfig',
)

INSTALLED_APPS = list(SHARED_APPS) + [app for app in TENANT_APPS if app not in SHARED_APPS]
DATABASE_ROUTERS = ('django_tenants.routers.TenantSyncRouter',)

MIDDLEWARE = [
    'django_tenants.middleware.main.TenantMainMiddleware', 
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'core.urls'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'],
    'APP_DIRS': True,
    'OPTIONS': {
        'context_processors': [
            'django.template.context_processors.debug',
            'django.template.context_processors.request',
            'django.contrib.auth.context_processors.auth',
            'django.contrib.messages.context_processors.messages',
            'core.context_processors.module_permissions',
        ],
    },
}]

WSGI_APPLICATION = 'core.wsgi.application'

# 🛡️ SECURITY FIX: Credentials loaded dynamically from environment
DATABASES = {
    'default': {
        'ENGINE': 'django_tenants.postgresql_backend',
        'NAME': os.environ.get('DB_NAME', 'agencyos_db'),
        'USER': os.environ.get('DB_USER', 'postgres'),
        'PASSWORD': os.environ.get('DB_PASSWORD', ''), 
        'HOST': os.environ.get('DB_HOST', '127.0.0.1'),
        'PORT': os.environ.get('DB_PORT', '5434'),
    }
}

AUTH_PASSWORD_VALIDATORS = [{'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'}]
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata' 
USE_I18N = True
USE_TZ = True
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_REDIRECT_URL = 'home'   
LOGOUT_REDIRECT_URL = 'login' 
LOGIN_URL = 'login'

EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True

# 🛡️ SECURITY FIX: SMTP credentials loaded dynamically
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', 'dharmender.rajput@highspring.in') 
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '') 
DEFAULT_FROM_EMAIL = f'AgencyOS Billing <{EMAIL_HOST_USER}>'