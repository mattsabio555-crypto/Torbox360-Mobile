# Torbox360 v5.6.2

**Torbox360 / Tormer360** transforma una PC en una experiencia de consola portable inspirada en Xbox 360 NXE. Está pensado para una PC instalada dentro de una carcasa Xbox 360: conectala a una TV o monitor y navegá el launcher con un control, conservando la potencia y la libertad de Windows.

## Novedades de la Guía integrada

El acceso **Guía integrada** de la barra superior abre una presentación navegable con tres páginas:

- **Bienvenida:** explica el propósito del proyecto y el flujo de arranque desde Windows hasta Xbox Cloud Gaming, Xenia, juegos locales y YouTube TV.
- **Controles:** resume los atajos de mando y teclado, la Guía rápida y el combo para cerrar aplicaciones.
- **Portabilidad:** incluye recomendaciones para conectar mandos, mantener ventilada la carcasa y volver al escritorio mediante **Modo Windows Dev**.

Recorré las páginas con **← / →**, cruceta o **LB / RB**; usá **A / Enter** para avanzar y **B / Esc** para volver. El estilo respeta los cuatro temas disponibles: `xbox_dark`, `xbox_360`, `wii_clean` y `spider_red`.

En una instalación nueva, la bienvenida se abre automáticamente después de la intro. En la última página, confirmá **Comenzar** con **A / Enter** para guardar `"first_run_completed": true` en `torbox_settings.json`. Si se cierra antes de completar, volverá a aparecer en el siguiente arranque. La guía sigue disponible manualmente desde el icono **(i)** o con **G**.

## Funciones

- Dashboard inspirado en Xbox, navegable con mando o teclado.
- Perfiles, Gamertag, avatares, onboarding y logros con Gamerscore.
- Integración con Xenia y acceso a juegos locales.
- Accesos a Xbox Cloud Gaming, YouTube TV y navegador.
- Música de fondo, SFX de interfaz y atajos de pista.
- Ajustes de audio, pantalla, control, red y temas visuales.
- Escáner de biblioteca y carátulas; recursos y preferencias portables.
- Guía rápida lateral para controlar la música, el volumen y las aplicaciones activas.

## Instalación portable

1. Descargá y extraé el paquete portable de Torbox360.
2. Conectá un control Xbox/compatible o usá teclado.
3. Ejecutá `Torbox360.exe`.
4. Para juegos de Xbox 360, colocá `xenia_canary.exe` en `Emuladores\Xenia\`. El launcher puede abrirse sin Xenia; los juegos que lo necesitan no estarán disponibles hasta agregar el ejecutable.
5. Agregá tus juegos en `Juegos\`. Las carpetas opcionales `Covers\`, `Musica\`, `Sounds\` y `Avatares\` están junto al launcher.

Se recomienda mantener ventiladas las entradas y salidas de aire del equipo. En Configuración > Sistema > Energía, elegí **Mejor rendimiento** si priorizás potencia, o **Equilibrado / Mejor eficiencia energética** para reducir consumo y temperatura.

## Controles

| Acción | Control | Teclado |
|---|---|---|
| Navegar | Cruceta / joystick | Flechas |
| Abrir o confirmar | A | Enter |
| Volver | B | Esc |
| Cambiar pista de música en el dashboard | LB / RB | N / Tab |
| Abrir/cerrar Guía rápida | Botón Guía | G |
| Cerrar juego o aplicación activa | Mantener Back + Start 1,5 s | Esc según la aplicación |
| Volver al escritorio | Tarjeta Modo Windows Dev | Seleccionar la tarjeta |

El atajo **Back + Start** requiere que un juego o aplicación esté activo. En las páginas de la Guía, **LB / RB** cambia de sección; en el dashboard cambia la pista. En la Guía rápida, flechas/cruceta navegan las opciones e izquierda/derecha ajustan el volumen seleccionado.

## Compilación desde código fuente

Se recomienda **MSYS2 UCRT64** en Windows con Python, Pygame, Pillow y PyInstaller instalados:

```bash
python -m pip install pygame pillow pyinstaller
python generar_logo.py
bash Compilar_Torbox360.sh
```

El script compila un ejecutable PyInstaller `--onefile` y espera el proyecto en `C:\Torbox\`, con `Icons\torbox_orbe.ico` disponible para el icono. El ejecutable resultante se copia a la carpeta del proyecto.

## Configuración

Los ajustes se guardan en `torbox_settings.json`; los datos de perfil, en `perfil.json`. Para restaurar los valores de fábrica, usá **Ajustes > Usuario > Restablecer perfil de fábrica**.
