import asyncio
import random
import pygame

# ---------------------------------------------------------------------------
# Konfiguracja poziomów trudności i palety kolorów
# ---------------------------------------------------------------------------
LEVELS = {
    "Łatwy": (10, 10, 12),
    "Średni": (14, 14, 28),
    "Trudny": (18, 14, 45),
}
DEFAULT_LEVEL = "Łatwy"

TILE_SIZE = 38
TILE_GAP = 4
HUD_HEIGHT = 76
PADDING = 14

PALETTE = {
    "bg": (24, 27, 34),
    "hud_bg": (33, 37, 47),
    "hud_border": (48, 54, 68),
    "hidden": (66, 74, 92),
    "hidden_hover": (82, 92, 114),
    "hidden_shadow": (44, 49, 62),
    "revealed": (42, 46, 56),
    "revealed_border": (54, 59, 72),
    "flag": (244, 180, 62),
    "mine": (235, 78, 86),
    "mine_trigger": (190, 35, 45),
    "wrong_flag": (235, 110, 50),
    "text_main": (236, 240, 248),
    "text_muted": (156, 165, 182),
    "btn_bg": (58, 123, 213),
    "btn_hover": (74, 140, 232),
    "btn_active": (92, 104, 128),
    "win": (86, 204, 138),
    "lose": (242, 92, 102),
}

NUMBER_COLORS = {
    1: (96, 165, 250),
    2: (74, 222, 128),
    3: (248, 113, 113),
    4: (192, 132, 252),
    5: (251, 146, 60),
    6: (45, 212, 191),
    7: (244, 114, 182),
    8: (203, 213, 225),
}


def create_font(size: int, bold: bool = False) -> pygame.font.Font:
    """Tworzy czcionkę z bezpiecznym fallbackiem dla środowisk web/WASM."""
    try:
        font = pygame.font.SysFont("segoeui,inter,arial,dejavusans", size, bold=bold)
        if font is not None:
            return font
    except Exception:
        pass
    return pygame.font.Font(None, size)


class Cell:
    """Reprezentuje pojedyncze pole na planszy Sapera."""

    def __init__(self, row: int, col: int) -> None:
        self.row = row
        self.col = col
        self.has_mine = False
        self.revealed = False
        self.flagged = False
        self.adjacent_mines = 0


class MinesweeperGame:
    """Główna logika gry, obsługa wejścia i renderowanie."""

    def __init__(self, level_name: str = DEFAULT_LEVEL) -> None:
        pygame.init()
        pygame.display.set_caption("Saper — Pygame-CE & Pygbag")

        self.font_hud = create_font(22, bold=True)
        self.font_btn = create_font(16, bold=True)
        self.font_cell = create_font(20, bold=True)
        self.font_banner = create_font(18, bold=True)

        self.level_name = level_name
        self.cols, self.rows, self.mine_count = LEVELS[level_name]
        self.screen = pygame.display.set_mode(self._calc_window_size())
        self.clock = pygame.time.Clock()

        self.reset_game()

    def _calc_window_size(self) -> tuple[int, int]:
        grid_w = self.cols * TILE_SIZE + (self.cols - 1) * TILE_GAP
        grid_h = self.rows * TILE_SIZE + (self.rows - 1) * TILE_GAP
        width = max(440, grid_w + 2 * PADDING)
        height = HUD_HEIGHT + grid_h + PADDING + 12
        return width, height

    def set_level(self, level_name: str) -> None:
        """Zmienia poziom trudności i dopasowuje rozmiar okna."""
        if level_name not in LEVELS:
            return
        self.level_name = level_name
        self.cols, self.rows, self.mine_count = LEVELS[level_name]
        self.screen = pygame.display.set_mode(self._calc_window_size())
        self.reset_game()

    def reset_game(self) -> None:
        """Resetuje planszę, liczniki i stan rozgrywki."""
        self.grid = [[Cell(r, c) for c in range(self.cols)] for r in range(self.rows)]
        self.mines_placed = False
        self.first_click_pos: tuple[int, int] | None = None
        self.triggered_mine: tuple[int, int] | None = None
        self.game_over = False
        self.won = False
        self.elapsed_seconds = 0.0
        self.timer_running = False
        self.hover_cell: tuple[int, int] | None = None
        self.hover_button: str | None = None

    def _neighbors(self, row: int, col: int) -> list[Cell]:
        result: list[Cell] = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                nr, nc = row + dr, col + dc
                if 0 <= nr < self.rows and 0 <= nc < self.cols:
                    result.append(self.grid[nr][nc])
        return result

    def _place_mines_safely(self, safe_row: int, safe_col: int) -> None:
        """Rozstawia miny tak, aby pierwsze kliknięcie oraz jego sąsiedzi byli bezpieczni."""
        forbidden = {(safe_row, safe_col)}
        for n in self._neighbors(safe_row, safe_col):
            forbidden.add((n.row, n.col))

        candidates = [
            (r, c)
            for r in range(self.rows)
            for c in range(self.cols)
            if (r, c) not in forbidden
        ]

        # Awaryjnie, gdyby plansza była bardzo mała względem liczby min
        if len(candidates) < self.mine_count:
            candidates = [
                (r, c)
                for r in range(self.rows)
                for c in range(self.cols)
                if (r, c) != (safe_row, safe_col)
            ]

        chosen = random.sample(candidates, k=min(self.mine_count, len(candidates)))
        for r, c in chosen:
            self.grid[r][c].has_mine = True

        for r in range(self.rows):
            for c in range(self.cols):
                cell = self.grid[r][c]
                if not cell.has_mine:
                    cell.adjacent_mines = sum(1 for n in self._neighbors(r, c) if n.has_mine)

        self.mines_placed = True
        self.first_click_pos = (safe_row, safe_col)
        self.timer_running = True

    def _reveal_flood(self, start_row: int, start_col: int) -> None:
        """Iteracyjnie odsłania puste pola i ich bezpośrednie otoczenie."""
        stack = [(start_row, start_col)]
        visited: set[tuple[int, int]] = set()

        while stack:
            r, c = stack.pop()
            if (r, c) in visited:
                continue
            visited.add((r, c))

            cell = self.grid[r][c]
            if cell.flagged:
                continue
            cell.revealed = True

            if cell.adjacent_mines == 0 and not cell.has_mine:
                for n in self._neighbors(r, c):
                    if not n.revealed and not n.flagged and not n.has_mine:
                        stack.append((n.row, n.col))

    def _check_win(self) -> None:
        """Sprawdza, czy wszystkie pola bez min zostały odsłonięte."""
        for r in range(self.rows):
            for c in range(self.cols):
                cell = self.grid[r][c]
                if not cell.has_mine and not cell.revealed:
                    return
        self.won = True
        self.game_over = True
        self.timer_running = False
        # Automatycznie oznacz pozostałe miny flagami dla ładnego efektu
        for r in range(self.rows):
            for c in range(self.cols):
                if self.grid[r][c].has_mine:
                    self.grid[r][c].flagged = True

    def reveal_cell(self, row: int, col: int) -> None:
        """Obsługuje odsłonięcie pola lewym przyciskiem myszy."""
        if self.game_over:
            return
        cell = self.grid[row][col]
        if cell.revealed or cell.flagged:
            return

        if not self.mines_placed:
            self._place_mines_safely(row, col)

        if cell.has_mine:
            cell.revealed = True
            self.triggered_mine = (row, col)
            self.game_over = True
            self.timer_running = False
            for r in range(self.rows):
                for c in range(self.cols):
                    if self.grid[r][c].has_mine:
                        self.grid[r][c].revealed = True
            return

        self._reveal_flood(row, col)
        self._check_win()

    def toggle_flag(self, row: int, col: int) -> None:
        """Stawia lub zdejmuje flagę prawym przyciskiem myszy."""
        if self.game_over:
            return
        cell = self.grid[row][col]
        if cell.revealed:
            return
        cell.flagged = not cell.flagged

    def _remaining_flags(self) -> int:
        used = sum(1 for r in range(self.rows) for c in range(self.cols) if self.grid[r][c].flagged)
        return self.mine_count - used

    def _grid_origin(self) -> tuple[int, int]:
        grid_w = self.cols * TILE_SIZE + (self.cols - 1) * TILE_GAP
        origin_x = (self.screen.get_width() - grid_w) // 2
        origin_y = HUD_HEIGHT + 6
        return origin_x, origin_y

    def _pixel_to_cell(self, x: int, y: int) -> tuple[int, int] | None:
        ox, oy = self._grid_origin()
        rel_x = x - ox
        rel_y = y - oy
        if rel_x < 0 or rel_y < 0:
            return None

        step = TILE_SIZE + TILE_GAP
        col = rel_x // step
        row = rel_y // step
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            return None

        in_tile_x = rel_x % step
        in_tile_y = rel_y % step
        if in_tile_x <= TILE_SIZE and in_tile_y <= TILE_SIZE:
            return int(row), int(col)
        return None

    def _button_rects(self) -> dict[str, pygame.Rect]:
        w = self.screen.get_width()
        rects: dict[str, pygame.Rect] = {}

        # Przyciski poziomów u góry
        lvl_w = 72
        lvl_h = 24
        gap = 6
        total_lvl_w = len(LEVELS) * lvl_w + (len(LEVELS) - 1) * gap
        start_x = (w - total_lvl_w) // 2
        for idx, name in enumerate(LEVELS):
            rx = start_x + idx * (lvl_w + gap)
            rects[f"level:{name}"] = pygame.Rect(rx, 8, lvl_w, lvl_h)

        # Przycisk Restart po prawej w dolnej części HUD
        restart_rect = pygame.Rect(w - PADDING - 92, 38, 92, 30)
        rects["restart"] = restart_rect
        return rects

    def handle_events(self) -> bool:
        """Przetwarza zdarzenia pygame. Zwraca False, gdy okno ma zostać zamknięte."""
        buttons = self._button_rects()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_r:
                    self.reset_game()
                elif event.key == pygame.K_1:
                    self.set_level("Łatwy")
                elif event.key == pygame.K_2:
                    self.set_level("Średni")
                elif event.key == pygame.K_3:
                    self.set_level("Trudny")

            elif event.type == pygame.MOUSEMOTION:
                mx, my = event.pos
                self.hover_cell = self._pixel_to_cell(mx, my)
                self.hover_button = None
                for key, rect in buttons.items():
                    if rect.collidepoint(mx, my):
                        self.hover_button = key
                        break

            elif event.type == pygame.MOUSEBUTTONDOWN:
                mx, my = event.pos
                for key, rect in buttons.items():
                    if rect.collidepoint(mx, my):
                        if key == "restart":
                            self.reset_game()
                        elif key.startswith("level:"):
                            self.set_level(key.split(":", 1)[1])
                        break
                else:
                    cell_pos = self._pixel_to_cell(mx, my)
                    if cell_pos is not None:
                        r, c = cell_pos
                        if event.button == 1:
                            self.reveal_cell(r, c)
                        elif event.button == 3:
                            self.toggle_flag(r, c)

        return True

    def update(self, dt: float) -> None:
        """Aktualizuje licznik czasu."""
        if self.timer_running and not self.game_over:
            self.elapsed_seconds += dt

    def _draw_flag(self, surface: pygame.Surface, rect: pygame.Rect) -> None:
        cx, cy = rect.center
        pole_x = cx - 4
        top_y = cy - 9
        bot_y = cy + 9

        # Maszt i podstawa
        pygame.draw.line(surface, PALETTE["text_main"], (pole_x, top_y), (pole_x, bot_y), 2)
        pygame.draw.line(surface, PALETTE["text_main"], (pole_x - 5, bot_y), (pole_x + 5, bot_y), 2)

        # Chorągiewka
        flag_poly = [(pole_x, top_y), (cx + 8, top_y + 4), (pole_x, top_y + 9)]
        pygame.draw.polygon(surface, PALETTE["flag"], flag_poly)

    def _draw_mine(self, surface: pygame.Surface, rect: pygame.Rect, exploded: bool) -> None:
        cx, cy = rect.center
        radius = 8
        color = (255, 230, 230) if exploded else (28, 30, 36)

        # Kolce miny
        for angle_deg in (0, 45, 90, 135):
            import math

            rad = math.radians(angle_deg)
            dx = int(math.cos(rad) * (radius + 4))
            dy = int(math.sin(rad) * (radius + 4))
            pygame.draw.line(surface, color, (cx - dx, cy - dy), (cx + dx, cy + dy), 2)

        pygame.draw.circle(surface, color, (cx, cy), radius)
        pygame.draw.circle(surface, (255, 255, 255), (cx - 2, cy - 2), 2)

    def draw_hud(self) -> None:
        """Rysuje górny pasek stanu, liczniki, poziomy i przycisk restartu."""
        w = self.screen.get_width()
        pygame.draw.rect(self.screen, PALETTE["hud_bg"], (0, 0, w, HUD_HEIGHT))
        pygame.draw.line(
            self.screen, PALETTE["hud_border"], (0, HUD_HEIGHT - 1), (w, HUD_HEIGHT - 1), 2
        )

        buttons = self._button_rects()

        # Przyciski wyboru poziomu
        for name in LEVELS:
            key = f"level:{name}"
            rect = buttons[key]
            is_selected = name == self.level_name
            is_hovered = self.hover_button == key
            bg = PALETTE["btn_bg"] if is_selected else (
                PALETTE["btn_active"] if is_hovered else PALETTE["hidden"]
            )
            pygame.draw.rect(self.screen, bg, rect, border_radius=6)
            txt = self.font_btn.render(name, True, PALETTE["text_main"])
            self.screen.blit(txt, txt.get_rect(center=rect.center))

        # Licznik min/flag po lewej
        rem = self._remaining_flags()
        rem_color = PALETTE["lose"] if rem < 0 else PALETTE["text_main"]
        flags_txt = self.font_hud.render(f"Miny: {rem:02d}", True, rem_color)
        self.screen.blit(flags_txt, (PADDING, 41))

        # Licznik czasu na środku / komunikat końca gry
        seconds_int = min(999, int(self.elapsed_seconds))
        time_txt = self.font_hud.render(f"Czas: {seconds_int:03d}s", True, PALETTE["text_main"])
        time_rect = time_txt.get_rect(center=(w // 2 - 20, 53))
        self.screen.blit(time_txt, time_rect)

        if self.game_over:
            status_str = "WYGRANA!" if self.won else "KONIEC GRY"
            status_col = PALETTE["win"] if self.won else PALETTE["lose"]
            status_txt = self.font_banner.render(status_str, True, status_col)
            status_rect = status_txt.get_rect(midleft=(time_rect.right + 14, 53))
            # Jeśli nie mieści się obok czasu, rysuj tuż przy przycisku Restart
            if status_rect.right > buttons["restart"].left - 6:
                status_rect.midright = (buttons["restart"].left - 8, 53)
            self.screen.blit(status_txt, status_rect)

        # Przycisk Restart
        r_rect = buttons["restart"]
        r_bg = PALETTE["btn_hover"] if self.hover_button == "restart" else PALETTE["btn_bg"]
        pygame.draw.rect(self.screen, r_bg, r_rect, border_radius=6)
        r_txt = self.font_btn.render("Restart (R)", True, PALETTE["text_main"])
        self.screen.blit(r_txt, r_txt.get_rect(center=r_rect.center))

    def draw_grid(self) -> None:
        """Rysuje siatkę kafelków, liczby, flagi i miny."""
        ox, oy = self._grid_origin()
        step = TILE_SIZE + TILE_GAP

        for r in range(self.rows):
            for c in range(self.cols):
                cell = self.grid[r][c]
                x = ox + c * step
                y = oy + r * step
                rect = pygame.Rect(x, y, TILE_SIZE, TILE_SIZE)
                is_hovered = (not self.game_over) and (self.hover_cell == (r, c))

                if cell.revealed:
                    if cell.has_mine:
                        is_trigger = self.triggered_mine == (r, c)
                        bg = PALETTE["mine_trigger"] if is_trigger else PALETTE["mine"]
                        pygame.draw.rect(self.screen, bg, rect, border_radius=6)
                        self._draw_mine(self.screen, rect, exploded=is_trigger)
                    else:
                        pygame.draw.rect(self.screen, PALETTE["revealed"], rect, border_radius=6)
                        pygame.draw.rect(
                            self.screen, PALETTE["revealed_border"], rect, width=1, border_radius=6
                        )
                        if cell.adjacent_mines > 0:
                            num_color = NUMBER_COLORS.get(cell.adjacent_mines, PALETTE["text_main"])
                            num_surf = self.font_cell.render(
                                str(cell.adjacent_mines), True, num_color
                            )
                            self.screen.blit(num_surf, num_surf.get_rect(center=rect.center))
                else:
                    # Delikatny cień pod nieodsłoniętym kafelkiem
                    shadow_rect = rect.move(0, 2)
                    pygame.draw.rect(
                        self.screen, PALETTE["hidden_shadow"], shadow_rect, border_radius=6
                    )

                    tile_bg = PALETTE["hidden_hover"] if is_hovered else PALETTE["hidden"]
                    pygame.draw.rect(self.screen, tile_bg, rect, border_radius=6)

                    # Błędna flaga po przegranej
                    if self.game_over and not self.won and cell.flagged and not cell.has_mine:
                        pygame.draw.rect(self.screen, PALETTE["wrong_flag"], rect, border_radius=6)
                        self._draw_flag(self.screen, rect)
                        pygame.draw.line(
                            self.screen,
                            PALETTE["text_main"],
                            (rect.left + 6, rect.top + 6),
                            (rect.right - 6, rect.bottom - 6),
                            2,
                        )
                    elif cell.flagged:
                        self._draw_flag(self.screen, rect)

    def draw(self) -> None:
        """Renderuje całą klatkę."""
        self.screen.fill(PALETTE["bg"])
        self.draw_hud()
        self.draw_grid()
        pygame.display.flip()


async def main() -> None:
    """Asynchroniczna pętla główna wymagana przez Pygbag."""
    game = MinesweeperGame(DEFAULT_LEVEL)
    running = True

    while running:
        dt = game.clock.tick(60) / 1000.0
        running = game.handle_events()
        game.update(dt)
        game.draw()
        await asyncio.sleep(0)

    pygame.quit()


if __name__ == "__main__":
    asyncio.run(main())