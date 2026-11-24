import os
import time
import math
import wave
import random
import subprocess
import board
import digitalio
from PIL import Image, ImageDraw
from adafruit_rgb_display import st7789


W, H = 240, 240
FPS = 20
ROWS, COLS = 20, 10
CELL = 10
BOARD_X, BOARD_Y = 8, 20

N_MATCH = 4
SCORE_PER_LEVEL = 150
BASE_FALL_INTERVAL = 0.55
MIN_FALL_INTERVAL = 0.14
HIGHSCORE_FILE = os.path.expanduser("~/pi-game/highscore.txt")
SOUND_DIR = "/tmp/color_stack_sfx"

# 블록 블라스트 스타일 색상 팔레트
BG_NAVY = (18, 22, 48)
WELL_BG = (10, 13, 29)
GRID_DOT = (32, 40, 74)
CARD_BG = (28, 35, 72)
CARD_HI = (42, 52, 102)
FRAME_BORDER = (96, 124, 215)
FRAME_DARK = (20, 25, 52)

TXT_WHITE = (255, 255, 255)
TXT_SOFT = (168, 184, 228)
GOLD = (255, 204, 48)
MINT = (68, 232, 142)
SKY = (92, 210, 255)
CORAL = (255, 88, 108)

COLORS = [
    (255, 74, 96),    # 코랄 레드
    (56, 154, 255),   # 일렉트릭 블루
    (46, 224, 132),   # 블라스트 그린
    (255, 198, 44),   # 썬샤인 옐로우
]

SHAPES = [
    [(0, -1), (0, 0), (0, 1), (0, 2)],
    [(0, 0), (0, 1), (1, 0), (1, 1)],
    [(0, -1), (0, 0), (0, 1), (-1, 0)],
    [(0, 0), (0, 1), (-1, 1), (1, 0)],
    [(0, -1), (0, 0), (-1, 0), (1, -1)],
    [(0, -1), (0, 0), (0, 1), (-1, -1)],
    [(0, -1), (0, 0), (0, 1), (-1, 1)],
]

cs = digitalio.DigitalInOut(board.CE0)
dc = digitalio.DigitalInOut(board.D25)
rst = digitalio.DigitalInOut(board.D24)

bl = digitalio.DigitalInOut(board.D26)
bl.switch_to_output()
bl.value = True

spi = board.SPI()
disp = st7789.ST7789(
    spi,
    width=W,
    height=H,
    rotation=180,
    y_offset=80,
    cs=cs,
    dc=dc,
    rst=rst,
    baudrate=24000000,
)


def make_button(pin):
    btn = digitalio.DigitalInOut(pin)
    btn.direction = digitalio.Direction.INPUT
    btn.pull = digitalio.Pull.UP
    return btn


BTN_UP = make_button(board.D17)
BTN_DOWN = make_button(board.D22)
BTN_LEFT = make_button(board.D27)
BTN_RIGHT = make_button(board.D23)
BTN_CENTER = make_button(board.D4)
BTN_DROP_INSTANT = make_button(board.D5)
BTN_MAIN_MENU = make_button(board.D6)


def write_tone_wav(path, notes):
    sample_rate = 22050
    with wave.open(path, "w") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        frames = bytearray()
        for freq, duration in notes:
            n_samples = int(sample_rate * duration)
            for i in range(n_samples):
                t = i / sample_rate
                env = max(0.0, 1.0 - (i / max(1, n_samples)))
                val = int(12000 * env * math.sin(2.0 * math.pi * freq * t))
                frames.extend(val.to_bytes(2, byteorder="little", signed=True))
        wav_file.writeframes(bytes(frames))


def init_sounds():
    os.makedirs(SOUND_DIR, exist_ok=True)
    files = {
        "start": (os.path.join(SOUND_DIR, "start.wav"), [(440, 0.07), (587, 0.07), (880, 0.10)]),
        "lock": (os.path.join(SOUND_DIR, "lock.wav"), [(190, 0.06)]),
        "clear": (os.path.join(SOUND_DIR, "clear.wav"), [(523, 0.06), (659, 0.08)]),
        "gameover": (os.path.join(SOUND_DIR, "gameover.wav"), [(392, 0.10), (330, 0.10), (262, 0.18)]),
    }
    for _, (path, notes) in files.items():
        if not os.path.exists(path):
            write_tone_wav(path, notes)
    return {k: v[0] for k, v in files.items()}


SOUNDS = init_sounds()


def play_sfx(name, chain=1):
    if name == "combo":
        path = os.path.join(SOUND_DIR, f"combo_{min(chain, 8)}.wav")
        if not os.path.exists(path):
            base = 520 + (min(chain, 8) - 1) * 90
            write_tone_wav(path, [(base, 0.06), (int(base * 1.25), 0.09)])
    else:
        path = SOUNDS.get(name)
    if path and os.path.exists(path):
        subprocess.Popen(
            ["aplay", "-q", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def load_highscore():
    if not os.path.exists(HIGHSCORE_FILE):
        return 0
    try:
        with open(HIGHSCORE_FILE, "r", encoding="utf-8") as f:
            return int(f.read().strip() or "0")
    except ValueError:
        return 0


def save_highscore(score):
    with open(HIGHSCORE_FILE, "w", encoding="utf-8") as f:
        f.write(str(score))


def new_grid():
    return [[None for _ in range(COLS)] for _ in range(ROWS)]


def new_piece():
    offsets = random.choice(SHAPES)
    cells = [(dr, dc, random.choice(COLORS)) for dr, dc in offsets]
    return {"r": 1, "c": COLS // 2, "cells": cells}


def get_board_cells(piece, r=None, c=None, cells=None):
    pr = piece["r"] if r is None else r
    pc = piece["c"] if c is None else c
    pcells = piece["cells"] if cells is None else cells
    return [(pr + dr, pc + dc, color) for dr, dc, color in pcells]


def can_place(grid, piece, r=None, c=None, cells=None):
    for br, bc, _ in get_board_cells(piece, r, c, cells):
        if bc < 0 or bc >= COLS or br >= ROWS:
            return False
        if br >= 0 and grid[br][bc] is not None:
            return False
    return True


def rotate_cells(cells):
    return [(dc, -dr, color) for dr, dc, color in cells]


def try_rotate(grid, piece):
    rotated = rotate_cells(piece["cells"])
    for kick_c in (0, -1, 1, -2, 2):
        if can_place(grid, piece, r=piece["r"], c=piece["c"] + kick_c, cells=rotated):
            piece["c"] += kick_c
            piece["cells"] = rotated
            return True
    return False


def lock_piece(grid, piece):
    for br, bc, color in get_board_cells(piece):
        if 0 <= br < ROWS and 0 <= bc < COLS:
            grid[br][bc] = color


def find_matches(grid):
    visited = [[False for _ in range(COLS)] for _ in range(ROWS)]
    groups = []
    for r in range(ROWS):
        for c in range(COLS):
            color = grid[r][c]
            if color is None or visited[r][c]:
                continue
            queue = [(r, c)]
            visited[r][c] = True
            idx = 0
            while idx < len(queue):
                cr, cc = queue[idx]
                idx += 1
                for nr, nc in ((cr - 1, cc), (cr + 1, cc), (cr, cc - 1), (cr, cc + 1)):
                    if 0 <= nr < ROWS and 0 <= nc < COLS:
                        if not visited[nr][nc] and grid[nr][nc] == color:
                            visited[nr][nc] = True
                            queue.append((nr, nc))
            if len(queue) >= N_MATCH:
                groups.append(queue)
    return groups


def apply_gravity(grid):
    for c in range(COLS):
        kept = [grid[r][c] for r in range(ROWS - 1, -1, -1) if grid[r][c] is not None]
        for idx, r in enumerate(range(ROWS - 1, -1, -1)):
            grid[r][c] = kept[idx] if idx < len(kept) else None


def calc_level(score):
    return score // SCORE_PER_LEVEL + 1


def calc_fall_interval(level):
    interval = BASE_FALL_INTERVAL - (level - 1) * 0.06
    return max(MIN_FALL_INTERVAL, interval)


img = Image.new("RGB", (W, H))
draw = ImageDraw.Draw(img)


def shift_rgb(color, delta):
    return tuple(max(0, min(255, ch + delta)) for ch in color)


def draw_card(x1, y1, x2, y2, bg=CARD_BG, border=FRAME_BORDER):
    draw.rectangle((x1, y1, x2, y2), fill=bg, outline=border)
    draw.line((x1 + 1, y1 + 1, x2 - 1, y1 + 1), fill=CARD_HI, width=1)
    draw.line((x1 + 1, y1 + 1, x1 + 1, y2 - 1), fill=CARD_HI, width=1)


def draw_blast_tile(x, y, size, color):
    # 블록 블라스트 느낌의 캔디/보석 블록 표현
    light = shift_rgb(color, 65)
    gloss = shift_rgb(color, 95)
    dark = shift_rgb(color, -65)

    draw.rectangle((x, y, x + size - 1, y + size - 1), fill=color)
    draw.line((x, y, x + size - 1, y), fill=light, width=1)
    draw.line((x, y, x, y + size - 1), fill=light, width=1)
    draw.line((x, y + size - 1, x + size - 1, y + size - 1), fill=dark, width=1)
    draw.line((x + size - 1, y, x + size - 1, y + size - 1), fill=dark, width=1)

    if size >= 8:
        draw.line((x + 2, y + 2, x + size - 3, y + 2), fill=gloss, width=1)
        draw.line((x + 2, y + 2, x + 2, y + size - 4), fill=gloss, width=1)


def draw_title_screen(best_score):
    draw.rectangle((0, 0, W - 1, H - 1), fill=BG_NAVY)

    # 상단 컬러 타일 스트립
    tile_w = 24
    start_x = (W - len(COLORS) * tile_w) // 2
    for idx, col in enumerate(COLORS):
        draw_blast_tile(start_x + idx * tile_w, 18, tile_w - 2, col)

    # 메인 타이틀 카드
    draw_card(18, 48, W - 19, 108, bg=CARD_BG, border=GOLD)
    draw.text((54, 60), "COLOR  STACK", fill=GOLD)
    draw.line((34, 80, W - 35, 80), fill=FRAME_DARK, width=1)
    draw.text((44, 88), "MATCH 4+ SAME BLOCKS", fill=TXT_SOFT)

    # 최고 기록 배지
    draw_card(34, 120, W - 35, 148, bg=WELL_BG, border=MINT)
    draw.text((58, 128), f"BEST SCORE : {best_score}", fill=MINT)

    # 시작 버튼 카드
    draw_card(24, 162, W - 25, 194, bg=(38, 56, 118), border=SKY)
    draw.text((40, 173), "PRESS CENTER TO PLAY", fill=TXT_WHITE)

    # 조작 요약
    draw.text((38, 208), "#5:DROP  #6:MENU", fill=TXT_SOFT)


def draw_board_grid():
    board_x2 = BOARD_X + COLS * CELL
    board_y2 = BOARD_Y + ROWS * CELL
    draw_card(BOARD_X - 3, BOARD_Y - 3, board_x2 + 2, board_y2 + 2, bg=CARD_BG, border=FRAME_BORDER)
    draw.rectangle((BOARD_X - 1, BOARD_Y - 1, board_x2, board_y2), fill=WELL_BG, outline=FRAME_DARK)

    for r in range(ROWS):
        for c in range(COLS):
            cx = BOARD_X + c * CELL + CELL // 2
            cy = BOARD_Y + r * CELL + CELL // 2
            draw.point((cx, cy), fill=GRID_DOT)


def render_screen(state, grid, current_piece, next_piece, score, best_score, level, chain):
    if state == "TITLE":
        draw_title_screen(best_score)
        disp.image(img)
        return

    draw.rectangle((0, 0, W - 1, H - 1), fill=BG_NAVY)
    draw_board_grid()

    for r in range(ROWS):
        for c in range(COLS):
            color = grid[r][c]
            if color is not None:
                draw_blast_tile(BOARD_X + c * CELL, BOARD_Y + r * CELL, CELL, color)

    if current_piece is not None and state in ("PLAYING", "CHAIN"):
        for br, bc, color in get_board_cells(current_piece):
            if 0 <= br < ROWS and 0 <= bc < COLS:
                draw_blast_tile(BOARD_X + bc * CELL, BOARD_Y + br * CELL, CELL, color)

    board_x2 = BOARD_X + COLS * CELL
    board_y2 = BOARD_Y + ROWS * CELL
    px = board_x2 + 8
    pw = W - 8 - px

    # 우측 카드 1: SCORE
    draw_card(px, BOARD_Y - 3, px + pw, 56, border=GOLD)
    draw.text((px + 8, BOARD_Y + 1), "SCORE", fill=GOLD)
    draw.text((px + 8, BOARD_Y + 15), str(score), fill=TXT_WHITE)

    # 우측 카드 2: BEST
    draw_card(px, 62, px + pw, 102, border=MINT)
    draw.text((px + 8, 66), "BEST", fill=MINT)
    draw.text((px + 8, 80), str(best_score), fill=TXT_WHITE)

    # 우측 카드 3: LEVEL
    draw_card(px, 108, px + pw, 148, border=SKY)
    draw.text((px + 8, 112), "LEVEL", fill=SKY)
    draw.text((px + 8, 126), str(level), fill=TXT_WHITE)

    # 우측 카드 4: NEXT
    draw_card(px, 154, px + pw, board_y2 + 2, border=FRAME_BORDER)
    draw.text((px + 8, 158), "NEXT", fill=TXT_SOFT)
    if next_piece is not None:
        for dr, dc, color in next_piece["cells"]:
            nx = px + (pw // 2) - 4 + dc * 8
            ny = 192 + dr * 8
            draw_blast_tile(nx, ny, 8, color)

    # 연쇄 콤보 배너
    if chain > 1:
        draw_card(BOARD_X + 10, BOARD_Y + 10, board_x2 - 10, BOARD_Y + 32, bg=CARD_BG, border=GOLD)
        draw.text((BOARD_X + 22, BOARD_Y + 16), f"x{chain} BLAST!", fill=GOLD)

    # 게임오버 카드
    if state == "GAMEOVER":
        draw_card(24, 66, W - 25, 174, bg=CARD_BG, border=CORAL)
        draw.text((76, 78), "GAME OVER", fill=CORAL)
        draw.line((40, 96, W - 41, 96), fill=FRAME_DARK, width=1)
        draw.text((48, 106), f"SCORE : {score}", fill=TXT_WHITE)
        draw.text((48, 124), f"BEST  : {best_score}", fill=MINT)
        draw.text((38, 146), "CENTER : PLAY AGAIN", fill=GOLD)

    disp.image(img)


def main():
    state = "TITLE"
    grid = new_grid()
    current_piece = None
    next_piece = None
    score = 0
    best_score = load_highscore()
    level = 1
    chain = 0

    last_fall = time.monotonic()
    last_move = 0.0
    last_drop = 0.0
    last_rot = 0.0
    last_hard = 0.0
    last_menu = 0.0

    def start_new_game():
        nonlocal state, grid, current_piece, next_piece, score, level, chain, last_fall
        grid = new_grid()
        current_piece = new_piece()
        next_piece = new_piece()
        score = 0
        level = 1
        chain = 0
        state = "PLAYING"
        last_fall = time.monotonic()
        play_sfx("start")

    def go_title():
        nonlocal state, current_piece, next_piece, chain
        current_piece = None
        next_piece = None
        chain = 0
        state = "TITLE"

    while True:
        loop_start = time.monotonic()
        now = loop_start

        if state != "TITLE" and (not BTN_MAIN_MENU.value) and (now - last_menu >= 0.25):
            last_menu = now
            go_title()
            time.sleep(0.15)

        if state == "TITLE":
            if not BTN_CENTER.value:
                start_new_game()
                time.sleep(0.2)

        elif state == "GAMEOVER":
            if not BTN_CENTER.value:
                start_new_game()
                time.sleep(0.2)

        elif state == "PLAYING":
            if not BTN_DROP_INSTANT.value and now - last_hard >= 0.20:
                while can_place(grid, current_piece, r=current_piece["r"] + 1):
                    current_piece["r"] += 1
                lock_piece(grid, current_piece)
                current_piece = None
                chain = 0
                state = "CHAIN"
                last_hard = now
                last_fall = now
                play_sfx("lock")

            elif not BTN_UP.value and now - last_rot >= 0.20:
                try_rotate(grid, current_piece)
                last_rot = now

            if not BTN_LEFT.value and now - last_move >= 0.12:
                if can_place(grid, current_piece, c=current_piece["c"] - 1):
                    current_piece["c"] -= 1
                last_move = now

            if not BTN_RIGHT.value and now - last_move >= 0.12:
                if can_place(grid, current_piece, c=current_piece["c"] + 1):
                    current_piece["c"] += 1
                last_move = now

            fall_interval = calc_fall_interval(level)
            soft_drop = (not BTN_DOWN.value) and (now - last_drop >= 0.06)

            if soft_drop or (now - last_fall >= fall_interval):
                if can_place(grid, current_piece, r=current_piece["r"] + 1):
                    current_piece["r"] += 1
                else:
                    lock_piece(grid, current_piece)
                    current_piece = None
                    chain = 0
                    state = "CHAIN"
                    play_sfx("lock")
                last_fall = now
                if soft_drop:
                    last_drop = now

        elif state == "CHAIN":
            groups = find_matches(grid)
            if groups:
                chain += 1
                gained = 0
                for group in groups:
                    for gr, gc in group:
                        grid[gr][gc] = None
                    count = len(group)
                    base = count * 10
                    bonus = max(0, count - N_MATCH) * 5
                    gained += (base + bonus) * chain
                score += gained
                level = calc_level(score)
                if score > best_score:
                    best_score = score
                    save_highscore(best_score)

                if chain > 1:
                    play_sfx("combo", chain=chain)
                else:
                    play_sfx("clear")

                render_screen(state, grid, None, next_piece, score, best_score, level, chain)
                time.sleep(0.22)
                apply_gravity(grid)
                render_screen(state, grid, None, next_piece, score, best_score, level, chain)
                time.sleep(0.18)
            else:
                chain = 0
                current_piece = next_piece
                next_piece = new_piece()
                if not can_place(grid, current_piece):
                    if score > best_score:
                        best_score = score
                        save_highscore(best_score)
                    state = "GAMEOVER"
                    play_sfx("gameover")
                else:
                    state = "PLAYING"
                    last_fall = time.monotonic()

        render_screen(state, grid, current_piece, next_piece, score, best_score, level, chain)
        elapsed = time.monotonic() - loop_start
        time.sleep(max(0.0, 1.0 / FPS - elapsed))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
