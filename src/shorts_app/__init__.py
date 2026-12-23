"""App de escritorio del generador de Shorts.

Capa aparte del motor (`shorts`): no cambia la detección, solo la lanza.
Estructura (MVP):
  domain/      modelos de la app (sin Qt)
  services/    contratos + implementaciones (lanzar el motor, leer el informe, preferencias…)
  presenters/  la lógica de la pantalla (sin Qt: se testea con vistas falsas)
  ui/          las vistas Qt (solo pintan y emiten eventos) y la hoja de estilos
  main.py      raíz de composición: crea y conecta todo
"""
__version__ = "0.80.2"
