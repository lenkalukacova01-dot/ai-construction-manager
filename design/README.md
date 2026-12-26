# Dizajnové podklady

- `blender/scene.py` vytvorí celú 3D scénu stavby aj ikony modulov (Blender ako knižnica `bpy` 5.3). Etapy budovy sú samostatné objekty `stage_1_zaklady` až `stage_4_strecha`.
- `blender/stavba.blend` je tá istá scéna na ručné úpravy.
- `make_icons.py` vytvorí ikony aplikácie z `apps/web/public/brand/app-icon-source.jpg`. Znak neprekresľuje, iba ho vyreže a prevzorkuje.

Farby, zaoblenia a tiene sú v `apps/web/src/app/globals.css`. Tmavý režim mení iba hodnoty tých istých premenných.
