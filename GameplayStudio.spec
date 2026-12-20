# -*- mode: python ; coding: utf-8 -*-
# Receta de PyInstaller para la app de escritorio. Se lanza con construir_app.bat.
# Un solo .exe hace de app (sin argumentos), de motor (`--motor <args>`), de recortador de
# pines (`--pines <args>`), de subidor a YouTube (`--subir <args>`), de montador (`--montaje <args>`)
# y de editor de Shorts (`--editar <args>`): ver shorts_app/__main__.py.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

a = Analysis(
    ["src/shorts_app/__main__.py"],
    pathex=["src"],
    datas=[("src/shorts_app/ui/resources", "shorts_app/ui/resources"),   # estilo, fuentes e iconos
           ("src/shorts/rendering/fonts", "shorts/rendering/fonts")]      # subtítulos de la voz
          + collect_data_files("googleapiclient")   # descripción de la API de YouTube (sin red)
          + collect_data_files("tzdata")
          + collect_data_files("rapidocr_onnxruntime"),   # modelos del OCR (nombres de jefe)
    hiddenimports=["shorts.cli", "shorts_app.main", "shorts_app.pin_cutter", "shorts_app.uploader",
                   "shorts_app.montage_maker", "shorts_app.short_editor",
                   "shorts_app.services.youtube.account", "rapidocr_onnxruntime"] + collect_submodules("tzdata"),
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="GameplayStudio",
    icon="src/shorts_app/ui/resources/app/gameplay-studio.ico",   # el del .exe en el Explorador y accesos directos
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="GameplayStudio")
