"""Conexión con YouTube (Data API v3). Necesita las librerías de Google
(`requirements-app.txt`); solo la importan la raíz de composición y el proceso de subida.

- `auth.py`     permiso OAuth del usuario (se guarda en la carpeta de datos de la app)
- `api.py`      llamadas a la API: canal, vídeos programados y subida reanudable
- `account.py`  `GoogleYouTubeAccount`, lo que usa la ventana (contrato `YouTubeAccount`)
"""
