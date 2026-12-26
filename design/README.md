# Dizajnové podklady

- `blender/scene.py` vytvorí celú 3D scénu stavby aj ikony modulov (Blender ako knižnica `bpy` 5.3). Etapy budovy sú samostatné objekty `stage_1_zaklady` až `stage_4_strecha`.
- `blender/stavba.blend` je tá istá scéna na ručné úpravy.
- `make_icons.py` vytvorí ikony aplikácie z `apps/web/public/brand/app-icon-source.jpg`. Znak neprekresľuje, iba ho vyreže a prevzorkuje.
- `make_video.py` zloží snímky zo `scene.py anim` do slučky na prihlásenie (`slucka-svetla.mp4`, `slucka-tmava.mp4` a maska okraja).
- `apps/web/public/media/stavba.glb` je tá istá scéna pre 3D na dashboarde (`scene.py glb`, potom `gltf-transform` s kompresiou meshopt). Otáča sa `zeriav_otoc`, vozík je `macka`.
- `apps/web/public/media/icons/*.webp` sú ikony modulov (`scene.py icon:<názov>`), názvy sú v `apps/web/src/lib/nav.ts`.

Farby, zaoblenia a tiene sú v `apps/web/src/app/globals.css`. Tmavý režim mení iba hodnoty tých istých premenných.
