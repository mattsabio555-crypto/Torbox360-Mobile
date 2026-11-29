import os
import runpy
import traceback

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE_DIR)

for carpeta in ["Assets", "Avatares", "Covers", "Icons", "Juegos", "Musica", "Sounds"]:
    os.makedirs(os.path.join(BASE_DIR, carpeta), exist_ok=True)

try:
    runpy.run_path(os.path.join(BASE_DIR, "torbox360_mobile.py"), run_name="__main__")
except Exception:
    err = traceback.format_exc()
    print("TORBOX360_ERROR:\n", err)
    try:
        import pygame
        pygame.init()
        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        font = pygame.font.SysFont(None, 26)
        lines = err.splitlines()[-18:]
        while True:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    raise SystemExit
            screen.fill((20, 0, 0))
            y = 30
            for line in lines:
                surf = font.render(line[:95], True, (255, 220, 220))
                screen.blit(surf, (20, y))
                y += 30
            pygame.display.flip()
    except Exception:
        pass
