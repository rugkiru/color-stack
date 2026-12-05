# =====================================================================
#  Color Stack  -  라즈베리파이 + ST7789 LCD 컬러 매치 퍼즐 게임
# ---------------------------------------------------------------------
#  게임 규칙
#   - 테트리스처럼 블록이 떨어지지만, 블록의 "칸마다" 색이 다르다.
#   - 같은 색이 상하좌우로 4개 이상 붙으면 사라진다.
#   - 사라진 뒤 위 블록이 아래로 내려오고(중력), 또 4개 이상 붙으면
#     다시 사라진다. 이것이 연쇄(콤보)이며 점수 배율이 올라간다.
#
#  코드 읽는 순서 (위에서 아래로)
#   1) import / 상수        : 필요한 도구와 게임 설정값
#   2) 하드웨어 초기화      : LCD 화면, 버튼 연결
#   3) 소리 / 점수 저장     : 효과음 만들기, 최고 기록 파일
#   4) 게임 규칙 함수       : 블록 생성, 이동 검사, 매치 찾기, 중력
#   5) 그리기 함수          : 화면에 그림 그리기
#   6) main()               : 게임이 실제로 돌아가는 반복문
# =====================================================================

# ---------- 1. 라이브러리 불러오기 ----------
import os          # 파일/폴더 경로 다루기
import time        # 시간 측정, 잠깐 멈추기(sleep)
import math        # sin 함수 (효과음 만들 때 사용)
import wave        # WAV 소리 파일 만들기
import random      # 무작위 블록/색 뽑기
import subprocess  # 다른 프로그램(aplay, 소리 재생) 실행하기
import board       # 라즈베리파이 핀 이름 (D17, CE0 등)
import digitalio   # 핀을 입력/출력으로 사용하기
from PIL import Image, ImageDraw          # 메모리 위에 그림을 그리는 도구
from adafruit_rgb_display import st7789   # ST7789 LCD 구동 드라이버


# ---------- 2. 게임 설정값 (상수) ----------
# 상수는 "게임 밸런스를 바꾸고 싶을 때" 여기만 고치면 된다.
W, H = 240, 240        # 화면 크기 (가로, 세로 픽셀)
FPS = 20               # 1초에 화면을 몇 번 그릴지
ROWS, COLS = 20, 10    # 게임판 크기: 세로 20칸, 가로 10칸
CELL = 10              # 한 칸의 크기 (10x10 픽셀)
BOARD_X, BOARD_Y = 8, 20   # 게임판이 화면에서 시작하는 위치 (왼쪽 위 모서리)

N_MATCH = 4                    # 같은 색이 몇 개 이상 붙으면 사라지는지
SCORE_PER_LEVEL = 150          # 몇 점마다 레벨이 오르는지
BASE_FALL_INTERVAL = 0.55      # 레벨 1에서 블록이 한 칸 떨어지는 간격(초)
MIN_FALL_INTERVAL = 0.14       # 아무리 빨라져도 이 값보다 느리게 (최고 속도 제한)
HIGHSCORE_FILE = os.path.expanduser("~/pi-game/highscore.txt")  # 최고 기록 저장 파일
SOUND_DIR = "/tmp/color_stack_sfx"                              # 효과음 파일 저장 폴더

# 색상은 (빨강, 초록, 파랑) 순서의 숫자 3개. 각각 0~255.
BG_NAVY = (18, 22, 48)         # 전체 배경
WELL_BG = (10, 13, 29)         # 게임판 안쪽 배경
GRID_DOT = (32, 40, 74)        # 게임판의 작은 점(격자 표시)
CARD_BG = (28, 35, 72)         # 정보 카드 배경
CARD_HI = (42, 52, 102)        # 카드 안쪽 밝은 선
FRAME_BORDER = (96, 124, 215)  # 기본 테두리
FRAME_DARK = (20, 25, 52)      # 어두운 테두리/구분선

TXT_WHITE = (255, 255, 255)    # 글자 색
TXT_SOFT = (168, 184, 228)
GOLD = (255, 204, 48)
MINT = (68, 232, 142)
SKY = (92, 210, 255)
CORAL = (255, 88, 108)

# 블록에 쓰이는 4가지 색
COLORS = [
    (255, 74, 96),    # 빨강
    (56, 154, 255),   # 파랑
    (46, 224, 132),   # 초록
    (255, 198, 44),   # 노랑
]

# 블록 모양 7종. 각 칸을 (행 오프셋, 열 오프셋)으로 표현한다.
# (0, 0)이 블록의 기준점이고, 나머지 칸이 기준점에서 얼마나 떨어졌는지 적은 것.
# 예) (0,-1) = 기준점 바로 왼쪽 칸, (1,0) = 기준점 바로 아래 칸
SHAPES = [
    [(0, -1), (0, 0), (0, 1), (0, 2)],     # I 모양 (일직선)
    [(0, 0), (0, 1), (1, 0), (1, 1)],      # O 모양 (정사각형)
    [(0, -1), (0, 0), (0, 1), (-1, 0)],    # T 모양
    [(0, 0), (0, 1), (-1, 1), (1, 0)],     # S/Z 계열
    [(0, -1), (0, 0), (-1, 0), (1, -1)],   # S/Z 계열
    [(0, -1), (0, 0), (0, 1), (-1, -1)],   # J 모양
    [(0, -1), (0, 0), (0, 1), (-1, 1)],    # L 모양
]


# ---------- 3. 하드웨어 초기화: LCD ----------
# LCD와 통신하는 데 필요한 핀 3개를 준비한다.
cs = digitalio.DigitalInOut(board.CE0)    # CS : 이 장치와 통신하겠다는 신호
dc = digitalio.DigitalInOut(board.D25)    # DC : 보내는 데이터가 명령인지 그림인지 구분
rst = digitalio.DigitalInOut(board.D24)   # RST: 화면 리셋

# 백라이트(화면 불빛) 켜기
bl = digitalio.DigitalInOut(board.D26)
bl.switch_to_output()   # 이 핀은 "출력"으로 사용
bl.value = True         # True = 켜짐

spi = board.SPI()       # SPI: 화면에 그림 데이터를 빠르게 보내는 통신 방식
disp = st7789.ST7789(
    spi,
    width=W,
    height=H,
    rotation=180,       # 화면을 180도 돌려서 표시
    y_offset=80,        # 이 LCD 모듈은 세로 위치를 80 보정해야 정상으로 보임
    cs=cs,
    dc=dc,
    rst=rst,
    baudrate=24000000,  # 통신 속도 24MHz
)


# ---------- 3-1. 하드웨어 초기화: 버튼 ----------
def make_button(pin):
    # 핀 하나를 "버튼 입력"으로 설정해서 돌려주는 함수
    btn = digitalio.DigitalInOut(pin)
    btn.direction = digitalio.Direction.INPUT
    btn.pull = digitalio.Pull.UP   # 풀업: 평소엔 True, 버튼을 누르면 False가 된다!
    return btn                     # (그래서 코드에서 "not BTN.value" = "눌렸다")


BTN_UP = make_button(board.D17)            # 위: 블록 회전
BTN_DOWN = make_button(board.D22)          # 아래: 빠르게 떨어뜨리기
BTN_LEFT = make_button(board.D27)          # 왼쪽 이동
BTN_RIGHT = make_button(board.D23)         # 오른쪽 이동
BTN_CENTER = make_button(board.D4)         # 가운데: 시작 / 다시 시작
BTN_DROP_INSTANT = make_button(board.D5)   # #5: 한 번에 바닥까지 떨어뜨리기
BTN_MAIN_MENU = make_button(board.D6)      # #6: 시작 화면으로 돌아가기


# ---------- 4. 효과음 ----------
def write_tone_wav(path, notes):
    # notes = [(주파수Hz, 길이초), ...] 목록으로 "삑" 소리 WAV 파일을 만든다.
    sample_rate = 22050   # 1초를 22050개의 숫자로 쪼개서 소리를 표현
    with wave.open(path, "w") as wav_file:
        wav_file.setnchannels(1)           # 모노 (스피커 1채널)
        wav_file.setsampwidth(2)           # 숫자 하나를 2바이트로 저장
        wav_file.setframerate(sample_rate)
        frames = bytearray()
        for freq, duration in notes:
            n_samples = int(sample_rate * duration)   # 이 음을 위해 필요한 숫자 개수
            for i in range(n_samples):
                t = i / sample_rate                   # 현재 시간(초)
                env = max(0.0, 1.0 - (i / max(1, n_samples)))   # 1 -> 0으로 점점 작아지는 볼륨
                # sin 파형 = 순수한 음. 12000은 최대 크기, env는 점점 줄어드는 볼륨
                val = int(12000 * env * math.sin(2.0 * math.pi * freq * t))
                frames.extend(val.to_bytes(2, byteorder="little", signed=True))
        wav_file.writeframes(bytes(frames))


def init_sounds():
    os.makedirs(SOUND_DIR, exist_ok=True)   # 폴더가 없으면 만든다
    # 게임에서 쓰는 기본 효과음 4개의 파일 경로와 음 구성
    files = {
        "start": (os.path.join(SOUND_DIR, "start.wav"), [(440, 0.07), (587, 0.07), (880, 0.10)]),
        "lock": (os.path.join(SOUND_DIR, "lock.wav"), [(190, 0.06)]),
        "clear": (os.path.join(SOUND_DIR, "clear.wav"), [(523, 0.06), (659, 0.08)]),
        "gameover": (os.path.join(SOUND_DIR, "gameover.wav"), [(392, 0.10), (330, 0.10), (262, 0.18)]),
    }
    for _, (path, notes) in files.items():
        if not os.path.exists(path):        # 파일이 없을 때만 새로 만든다
            write_tone_wav(path, notes)
    return {k: v[0] for k, v in files.items()}   # {"start": 경로, ...} 형태로 돌려줌


SOUNDS = init_sounds()   # 프로그램 시작 시 한 번만 실행


def play_sfx(name, chain=1):
    # 효과음 재생. name: "start", "lock", "clear", "gameover", "combo"
    if name == "combo":
        # 콤보 소리는 연쇄 횟수(최대 8)에 따라 음이 점점 높아진다.
        path = os.path.join(SOUND_DIR, f"combo_{min(chain, 8)}.wav")
        if not os.path.exists(path):
            base = 520 + (min(chain, 8) - 1) * 90
            write_tone_wav(path, [(base, 0.06), (int(base * 1.25), 0.09)])
    else:
        path = SOUNDS.get(name)
    if path and os.path.exists(path):
        # Popen은 소리가 끝나길 기다리지 않고 바로 다음 줄로 넘어간다.
        # (기다리면 소리가 나는 동안 게임이 멈춰버림)
        subprocess.Popen(
            ["aplay", "-q", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


# ---------- 5. 최고 기록 저장 / 불러오기 ----------
def load_highscore():
    if not os.path.exists(HIGHSCORE_FILE):   # 파일이 아직 없으면 0점
        return 0
    try:
        with open(HIGHSCORE_FILE, "r", encoding="utf-8") as f:
            return int(f.read().strip() or "0")   # 글자를 숫자로 바꿈, 비어 있으면 0
    except ValueError:                            # 숫자가 아닌 내용이 들어 있으면 0
        return 0


def save_highscore(score):
    with open(HIGHSCORE_FILE, "w", encoding="utf-8") as f:
        f.write(str(score))   # 숫자를 글자로 바꿔 파일에 쓴다


# ---------- 6. 게임 규칙 함수 ----------
def new_grid():
    # 20줄 x 10칸의 빈 게임판. None = 빈칸, 색 값이 들어 있으면 블록이 있는 칸.
    # 접근 방법: grid[행][열]
    return [[None for _ in range(COLS)] for _ in range(ROWS)]


def new_piece():
    # 새 블록 하나를 만든다.
    offsets = random.choice(SHAPES)   # 모양 7개 중 하나 무작위
    # 모양의 각 칸마다 색을 따로 무작위로 정한다. (Color Stack의 핵심 특징)
    cells = [(dr, dc, random.choice(COLORS)) for dr, dc in offsets]
    # r: 현재 행, c: 현재 열(가운데에서 시작), cells: 칸 목록
    return {"r": 1, "c": COLS // 2, "cells": cells}


def get_board_cells(piece, r=None, c=None, cells=None):
    # 블록의 각 칸이 게임판의 "어느 행/열"에 있는지 계산한다.
    # r, c, cells를 주면 "만약 이 위치/모양이라면?" 하고 가정해서 계산할 수 있다.
    pr = piece["r"] if r is None else r
    pc = piece["c"] if c is None else c
    pcells = piece["cells"] if cells is None else cells
    return [(pr + dr, pc + dc, color) for dr, dc, color in pcells]


def can_place(grid, piece, r=None, c=None, cells=None):
    # 블록을 그 위치에 둘 수 있는가? (True / False)
    for br, bc, _ in get_board_cells(piece, r, c, cells):
        if bc < 0 or bc >= COLS or br >= ROWS:   # 왼쪽/오른쪽 벽 또는 바닥을 넘어감
            return False
        if br >= 0 and grid[br][bc] is not None: # 이미 블록이 있는 칸과 겹침
            return False
    return True


def rotate_cells(cells):
    # 시계 방향 90도 회전: (행, 열) -> (열, -행)
    return [(dc, -dr, color) for dr, dc, color in cells]


def try_rotate(grid, piece):
    # 회전을 시도한다. 벽에 걸리면 좌우로 밀어서(킥) 들어갈 수 있는지 확인한다.
    rotated = rotate_cells(piece["cells"])
    for kick_c in (0, -1, 1, -2, 2):    # 제자리 -> 왼쪽1 -> 오른쪽1 -> 왼쪽2 -> 오른쪽2 순서로 시도
        if can_place(grid, piece, r=piece["r"], c=piece["c"] + kick_c, cells=rotated):
            piece["c"] += kick_c         # 들어가는 위치를 찾았으면 이동하고
            piece["cells"] = rotated     # 회전한 모양으로 바꾼다
            return True
    return False                         # 어디에도 안 들어가면 회전 취소


def lock_piece(grid, piece):
    # 바닥에 닿은 블록을 게임판에 "굳힌다" (grid에 색을 기록)
    for br, bc, color in get_board_cells(piece):
        if 0 <= br < ROWS and 0 <= bc < COLS:
            grid[br][bc] = color


def find_matches(grid):
    # 같은 색이 N_MATCH개 이상 붙은 덩어리를 모두 찾는다. (BFS: 너비 우선 탐색)
    # 반환값: 덩어리 목록. 덩어리 하나 = [(행, 열), (행, 열), ...]
    visited = [[False for _ in range(COLS)] for _ in range(ROWS)]   # 이미 확인한 칸 표시
    groups = []
    for r in range(ROWS):
        for c in range(COLS):
            color = grid[r][c]
            if color is None or visited[r][c]:   # 빈칸이거나 이미 확인했으면 건너뜀
                continue
            # 이 칸에서 출발해 같은 색으로 이어진 칸을 전부 모은다.
            queue = [(r, c)]
            visited[r][c] = True
            idx = 0
            while idx < len(queue):              # queue에 확인할 칸이 남아 있는 동안 반복
                cr, cc = queue[idx]
                idx += 1
                # 위, 아래, 왼쪽, 오른쪽 이웃 칸 확인
                for nr, nc in ((cr - 1, cc), (cr + 1, cc), (cr, cc - 1), (cr, cc + 1)):
                    if 0 <= nr < ROWS and 0 <= nc < COLS:           # 게임판 안인가?
                        if not visited[nr][nc] and grid[nr][nc] == color:   # 같은 색이고 처음 보는 칸?
                            visited[nr][nc] = True
                            queue.append((nr, nc))                  # 확인할 목록에 추가
            if len(queue) >= N_MATCH:            # 덩어리 크기가 4 이상이면 제거 대상
                groups.append(queue)
    return groups


def apply_gravity(grid):
    # 빈칸 위에 떠 있는 블록들을 아래로 내린다. 열(세로줄)마다 따로 처리한다.
    for c in range(COLS):
        # 1) 이 열에서 블록이 있는 칸만 아래부터 위로 순서대로 모은다.
        kept = [grid[r][c] for r in range(ROWS - 1, -1, -1) if grid[r][c] is not None]
        # 2) 맨 아래부터 모은 블록을 차례로 채우고, 남는 위쪽은 빈칸(None)으로 둔다.
        for idx, r in enumerate(range(ROWS - 1, -1, -1)):
            grid[r][c] = kept[idx] if idx < len(kept) else None


def calc_level(score):
    # 150점마다 1레벨 증가 (0~149점: 1레벨, 150~299점: 2레벨 ...)
    return score // SCORE_PER_LEVEL + 1


def calc_fall_interval(level):
    # 레벨이 오를수록 떨어지는 간격이 0.06초씩 짧아진다. 단, 최솟값(0.14초)보다는 작아지지 않는다.
    interval = BASE_FALL_INTERVAL - (level - 1) * 0.06
    return max(MIN_FALL_INTERVAL, interval)


# ---------- 7. 그리기 ----------
# 바로 LCD에 그리지 않고, 먼저 메모리 속 그림판(img)에 완성해서 한 번에 LCD로 보낸다.
# (그래야 화면이 깜빡이지 않는다.)
img = Image.new("RGB", (W, H))
draw = ImageDraw.Draw(img)   # draw로 img 위에 선, 사각형, 글자를 그린다


def shift_rgb(color, delta):
    # 색을 밝게(+) 또는 어둡게(-) 만든다. 0~255 범위를 벗어나지 않게 자른다.
    return tuple(max(0, min(255, ch + delta)) for ch in color)


def draw_card(x1, y1, x2, y2, bg=CARD_BG, border=FRAME_BORDER):
    # 테두리가 있는 네모 카드. 왼쪽/위쪽에 밝은 선을 넣어 입체감을 준다.
    draw.rectangle((x1, y1, x2, y2), fill=bg, outline=border)
    draw.line((x1 + 1, y1 + 1, x2 - 1, y1 + 1), fill=CARD_HI, width=1)
    draw.line((x1 + 1, y1 + 1, x1 + 1, y2 - 1), fill=CARD_HI, width=1)


def draw_blast_tile(x, y, size, color):
    # 블록 한 칸을 사탕/보석처럼 입체적으로 그린다.
    light = shift_rgb(color, 65)    # 밝은 색 (위, 왼쪽 테두리)
    gloss = shift_rgb(color, 95)    # 더 밝은 색 (반짝이는 광택)
    dark = shift_rgb(color, -65)    # 어두운 색 (아래, 오른쪽 테두리)

    # 기본 색으로 사각형을 채우고
    draw.rectangle((x, y, x + size - 1, y + size - 1), fill=color)
    # 위, 왼쪽은 밝게 / 아래, 오른쪽은 어둡게 선을 그어 튀어나온 느낌을 낸다.
    draw.line((x, y, x + size - 1, y), fill=light, width=1)
    draw.line((x, y, x, y + size - 1), fill=light, width=1)
    draw.line((x, y + size - 1, x + size - 1, y + size - 1), fill=dark, width=1)
    draw.line((x + size - 1, y, x + size - 1, y + size - 1), fill=dark, width=1)

    # 크기가 충분히 클 때만 안쪽에 광택선을 추가
    if size >= 8:
        draw.line((x + 2, y + 2, x + size - 3, y + 2), fill=gloss, width=1)
        draw.line((x + 2, y + 2, x + 2, y + size - 4), fill=gloss, width=1)


def draw_title_screen(best_score):
    # 시작 화면 전체를 그린다.
    draw.rectangle((0, 0, W - 1, H - 1), fill=BG_NAVY)   # 배경

    # 맨 위 4색 타일 장식 (가운데 정렬)
    tile_w = 24
    start_x = (W - len(COLORS) * tile_w) // 2
    for idx, col in enumerate(COLORS):
        draw_blast_tile(start_x + idx * tile_w, 18, tile_w - 2, col)

    # 제목 카드
    draw_card(18, 48, W - 19, 108, bg=CARD_BG, border=GOLD)
    draw.text((54, 60), "COLOR  STACK", fill=GOLD)
    draw.line((34, 80, W - 35, 80), fill=FRAME_DARK, width=1)
    draw.text((44, 88), "MATCH 4+ SAME BLOCKS", fill=TXT_SOFT)

    # 최고 기록 카드
    draw_card(34, 120, W - 35, 148, bg=WELL_BG, border=MINT)
    draw.text((58, 128), f"BEST SCORE : {best_score}", fill=MINT)

    # 시작 안내 카드
    draw_card(24, 162, W - 25, 194, bg=(38, 56, 118), border=SKY)
    draw.text((40, 173), "PRESS CENTER TO PLAY", fill=TXT_WHITE)

    # 맨 아래 조작 안내
    draw.text((38, 208), "#5:DROP  #6:MENU", fill=TXT_SOFT)


def draw_board_grid():
    # 게임판의 틀(테두리)과 칸마다 찍힌 작은 점을 그린다.
    board_x2 = BOARD_X + COLS * CELL   # 게임판 오른쪽 끝 x좌표
    board_y2 = BOARD_Y + ROWS * CELL   # 게임판 아래쪽 끝 y좌표
    draw_card(BOARD_X - 3, BOARD_Y - 3, board_x2 + 2, board_y2 + 2, bg=CARD_BG, border=FRAME_BORDER)
    draw.rectangle((BOARD_X - 1, BOARD_Y - 1, board_x2, board_y2), fill=WELL_BG, outline=FRAME_DARK)

    # 칸의 정중앙마다 점을 하나씩 찍어 격자를 표현
    for r in range(ROWS):
        for c in range(COLS):
            cx = BOARD_X + c * CELL + CELL // 2
            cy = BOARD_Y + r * CELL + CELL // 2
            draw.point((cx, cy), fill=GRID_DOT)


def render_screen(state, grid, current_piece, next_piece, score, best_score, level, chain):
    # 현재 상태(state)에 맞는 화면을 그려서 LCD로 보낸다.
    # 시작 화면이면 제목 화면만 그리고 끝낸다.
    if state == "TITLE":
        draw_title_screen(best_score)
        disp.image(img)    # 완성된 그림을 LCD로 전송
        return

    # --- 여기부터는 게임 화면 ---
    draw.rectangle((0, 0, W - 1, H - 1), fill=BG_NAVY)   # 이전 화면을 지우고 배경부터 다시 그림
    draw_board_grid()                                     # 게임판 틀

    # 1) 이미 쌓여 있는 블록 그리기. grid의 (행, 열)을 화면 픽셀 좌표로 바꿔서 그린다.
    for r in range(ROWS):
        for c in range(COLS):
            color = grid[r][c]
            if color is not None:
                draw_blast_tile(BOARD_X + c * CELL, BOARD_Y + r * CELL, CELL, color)

    # 2) 지금 떨어지는 블록 그리기 (게임 중, 연쇄 처리 중에만)
    if current_piece is not None and state in ("PLAYING", "CHAIN"):
        for br, bc, color in get_board_cells(current_piece):
            if 0 <= br < ROWS and 0 <= bc < COLS:   # 화면 위로 삐져나간 칸은 그리지 않음
                draw_blast_tile(BOARD_X + bc * CELL, BOARD_Y + br * CELL, CELL, color)

    # 3) 오른쪽 정보 영역의 위치 계산
    board_x2 = BOARD_X + COLS * CELL
    board_y2 = BOARD_Y + ROWS * CELL
    px = board_x2 + 8      # 정보 카드의 시작 x
    pw = W - 8 - px        # 정보 카드의 폭

    # 카드 1: 현재 점수
    draw_card(px, BOARD_Y - 3, px + pw, 56, border=GOLD)
    draw.text((px + 8, BOARD_Y + 1), "SCORE", fill=GOLD)
    draw.text((px + 8, BOARD_Y + 15), str(score), fill=TXT_WHITE)

    # 카드 2: 최고 점수
    draw_card(px, 62, px + pw, 102, border=MINT)
    draw.text((px + 8, 66), "BEST", fill=MINT)
    draw.text((px + 8, 80), str(best_score), fill=TXT_WHITE)

    # 카드 3: 현재 레벨
    draw_card(px, 108, px + pw, 148, border=SKY)
    draw.text((px + 8, 112), "LEVEL", fill=SKY)
    draw.text((px + 8, 126), str(level), fill=TXT_WHITE)

    # 카드 4: 다음에 나올 블록 미리보기 (8x8 크기의 작은 타일로 그림)
    draw_card(px, 154, px + pw, board_y2 + 2, border=FRAME_BORDER)
    draw.text((px + 8, 158), "NEXT", fill=TXT_SOFT)
    if next_piece is not None:
        for dr, dc, color in next_piece["cells"]:
            nx = px + (pw // 2) - 4 + dc * 8
            ny = 192 + dr * 8
            draw_blast_tile(nx, ny, 8, color)

    # 4) 2연쇄 이상이면 "x2 BLAST!" 같은 배너 표시
    if chain > 1:
        draw_card(BOARD_X + 10, BOARD_Y + 10, board_x2 - 10, BOARD_Y + 32, bg=CARD_BG, border=GOLD)
        draw.text((BOARD_X + 22, BOARD_Y + 16), f"x{chain} BLAST!", fill=GOLD)

    # 5) 게임오버 상태이면 결과 카드를 맨 위에 덮어 그림
    if state == "GAMEOVER":
        draw_card(24, 66, W - 25, 174, bg=CARD_BG, border=CORAL)
        draw.text((76, 78), "GAME OVER", fill=CORAL)
        draw.line((40, 96, W - 41, 96), fill=FRAME_DARK, width=1)
        draw.text((48, 106), f"SCORE : {score}", fill=TXT_WHITE)
        draw.text((48, 124), f"BEST  : {best_score}", fill=MINT)
        draw.text((38, 146), "CENTER : PLAY AGAIN", fill=GOLD)

    disp.image(img)   # 완성된 그림을 LCD로 전송


# ---------- 8. 메인 게임 루프 ----------
# 게임의 "상태"(state)는 4가지이며, 상태에 따라 하는 일이 달라진다.
#   TITLE    : 시작 화면. CENTER 누르면 게임 시작
#   PLAYING  : 블록을 조작하는 중
#   CHAIN    : 블록이 굳은 뒤, 사라질 블록을 찾고 제거하고 내리는 중 (입력 무시)
#   GAMEOVER : 게임 오버 화면. CENTER 누르면 다시 시작
def main():
    # 게임 데이터 초기값
    state = "TITLE"
    grid = new_grid()
    current_piece = None         # 지금 떨어지는 블록
    next_piece = None            # 다음에 나올 블록
    score = 0
    best_score = load_highscore()   # 파일에서 최고 기록 불러오기
    level = 1
    chain = 0                    # 현재 연쇄 횟수

    # 각 동작을 "마지막으로 한 시각". 버튼을 꾹 눌렀을 때 너무 빨리 반복되지 않게 하는 용도.
    last_fall = time.monotonic()
    last_move = 0.0
    last_drop = 0.0
    last_rot = 0.0
    last_hard = 0.0
    last_menu = 0.0

    def start_new_game():
        # 새 게임 시작: 모든 값을 처음 상태로 되돌린다.
        # nonlocal = 바깥(main)의 변수를 이 함수 안에서 바꾸겠다는 뜻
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
        # 시작 화면으로 돌아가기
        nonlocal state, current_piece, next_piece, chain
        current_piece = None
        next_piece = None
        chain = 0
        state = "TITLE"

    # 게임이 꺼질 때까지 계속 반복되는 무한 루프. 1바퀴 = 화면 1프레임.
    while True:
        loop_start = time.monotonic()   # 이 프레임이 시작된 시각 (프레임 시간 조절용)
        now = loop_start

        # 어떤 화면에서든(시작 화면 제외) #6 버튼을 누르면 시작 화면으로 이동
        if state != "TITLE" and (not BTN_MAIN_MENU.value) and (now - last_menu >= 0.25):
            last_menu = now
            go_title()
            time.sleep(0.15)   # 버튼 중복 인식 방지

        # ----- 시작 화면 -----
        if state == "TITLE":
            if not BTN_CENTER.value:   # 가운데 버튼이 눌렸다면
                start_new_game()
                time.sleep(0.2)

        # ----- 게임 오버 화면 -----
        elif state == "GAMEOVER":
            if not BTN_CENTER.value:   # 가운데 버튼으로 재시작
                start_new_game()
                time.sleep(0.2)

        # ----- 플레이 중 -----
        elif state == "PLAYING":
            # (1) 즉시 낙하(#5) 또는 회전(UP). 둘 중 하나만 처리 (elif)
            if not BTN_DROP_INSTANT.value and now - last_hard >= 0.20:
                # 더 못 내려갈 때까지 한 칸씩 계속 내린다.
                while can_place(grid, current_piece, r=current_piece["r"] + 1):
                    current_piece["r"] += 1
                lock_piece(grid, current_piece)   # 바닥에 굳히고
                current_piece = None
                chain = 0
                state = "CHAIN"                   # 매치 검사 단계로 이동
                last_hard = now
                last_fall = now
                play_sfx("lock")

            elif not BTN_UP.value and now - last_rot >= 0.20:   # 0.2초에 한 번만 회전
                try_rotate(grid, current_piece)
                last_rot = now

            # (2) 왼쪽 이동: 0.12초에 한 번씩. 갈 수 있을 때만 이동.
            if not BTN_LEFT.value and now - last_move >= 0.12:
                if can_place(grid, current_piece, c=current_piece["c"] - 1):
                    current_piece["c"] -= 1
                last_move = now

            # (3) 오른쪽 이동
            if not BTN_RIGHT.value and now - last_move >= 0.12:
                if can_place(grid, current_piece, c=current_piece["c"] + 1):
                    current_piece["c"] += 1
                last_move = now

            # (4) 아래로 떨어지기
            fall_interval = calc_fall_interval(level)   # 현재 레벨의 낙하 간격
            soft_drop = (not BTN_DOWN.value) and (now - last_drop >= 0.06)   # 아래 버튼을 누르면 빠르게

            # 아래 버튼을 눌렀거나, 낙하 시간이 지났으면 한 칸 내려간다.
            if soft_drop or (now - last_fall >= fall_interval):
                if can_place(grid, current_piece, r=current_piece["r"] + 1):
                    current_piece["r"] += 1       # 아래가 비어 있으면 한 칸 이동
                else:
                    lock_piece(grid, current_piece)   # 더 못 내려가면 굳히고
                    current_piece = None
                    chain = 0
                    state = "CHAIN"                   # 매치 검사 단계로
                    play_sfx("lock")
                last_fall = now
                if soft_drop:
                    last_drop = now

        # ----- 연쇄 처리: 제거 -> 중력 -> 다시 검사 (매치가 없을 때까지 반복) -----
        elif state == "CHAIN":
            groups = find_matches(grid)   # 4개 이상 붙은 덩어리 찾기
            if groups:
                chain += 1                # 연쇄 횟수 증가
                gained = 0                # 이번에 얻을 점수
                for group in groups:
                    for gr, gc in group:
                        grid[gr][gc] = None   # 덩어리의 모든 칸을 지운다
                    count = len(group)                         # 지운 블록 수
                    base = count * 10                          # 기본 점수: 1개당 10점
                    bonus = max(0, count - N_MATCH) * 5        # 4개 초과분은 1개당 5점 추가
                    gained += (base + bonus) * chain           # 연쇄 횟수만큼 배율 적용
                score += gained
                level = calc_level(score)
                # 최고 기록을 넘으면 바로 파일에 저장 (갑자기 꺼져도 기록 유지)
                if score > best_score:
                    best_score = score
                    save_highscore(best_score)

                # 효과음: 2연쇄 이상이면 콤보음, 1연쇄면 일반 제거음
                if chain > 1:
                    play_sfx("combo", chain=chain)
                else:
                    play_sfx("clear")

                # 지워진 모습을 잠깐 보여주고, 중력을 적용한 모습도 잠깐 보여준다. (연출용)
                render_screen(state, grid, None, next_piece, score, best_score, level, chain)
                time.sleep(0.22)
                apply_gravity(grid)
                render_screen(state, grid, None, next_piece, score, best_score, level, chain)
                time.sleep(0.18)
                # 다음 프레임에도 state는 CHAIN이므로, 내려온 블록으로 또 매치가 생겼는지 다시 검사한다.
            else:
                # 더 이상 지울 블록이 없다 -> 연쇄 종료, 다음 블록 투입
                chain = 0
                current_piece = next_piece    # 미리보기였던 블록이 이제 조작 블록이 됨
                next_piece = new_piece()      # 새 미리보기 블록 생성
                if not can_place(grid, current_piece):
                    # 새 블록이 나올 자리가 막혀 있으면 게임 오버
                    if score > best_score:
                        best_score = score
                        save_highscore(best_score)
                    state = "GAMEOVER"
                    play_sfx("gameover")
                else:
                    state = "PLAYING"
                    last_fall = time.monotonic()

        # ----- 매 프레임 끝: 화면 그리고 속도 맞추기 -----
        render_screen(state, grid, current_piece, next_piece, score, best_score, level, chain)
        elapsed = time.monotonic() - loop_start               # 이번 프레임에 걸린 시간
        time.sleep(max(0.0, 1.0 / FPS - elapsed))             # 남는 시간만큼 쉬어서 FPS를 일정하게 유지


# 이 파일을 직접 실행했을 때만 게임을 시작한다. (다른 파일에서 import하면 실행 안 됨)
if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:   # 터미널에서 Ctrl+C를 누르면 오류 없이 조용히 종료
        pass
