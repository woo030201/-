# -*- coding: utf-8 -*-
"""
기관일지 기록과 그래프 - 추가 기능: 기록 수정 · 삭제
실행 방법: streamlit run app.py
"""
import math
import random
from datetime import date, datetime, time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

# ---------------------------------------------------------
# 0) 설정값: 저장 파일 위치, 열(컬럼) 이름, 항목별 정상 범위와 표시 형식
# ---------------------------------------------------------
DATA_DIR = Path("data")                      # 데이터 폴더
DATA_FILE = DATA_DIR / "records.csv"         # 기록을 저장할 CSV 파일

COLUMNS = ["날짜", "시간", "냉각수온도(℃)", "윤활유압력(bar)", "회전수(RPM)"]

# 항목별 정상 범위 (예시 값입니다. 실제 기관 매뉴얼 값으로 바꿔서 쓰세요)
# fmt: 요약 카드에 숫자를 어떤 모양으로 보여줄지 정하는 형식
NORMAL_RANGES = {
    "냉각수온도(℃)": {"title": "🌡️ 냉각수 온도", "low": 70.0, "high": 85.0, "fmt": "{:.1f} ℃"},
    "윤활유압력(bar)": {"title": "🛢️ 윤활유 압력", "low": 3.5, "high": 4.5, "fmt": "{:.2f} bar"},
    "회전수(RPM)": {"title": "⚙️ 주기관 회전수", "low": 350, "high": 650, "fmt": "{:,.0f} RPM"},
}


# ---------------------------------------------------------
# 1) CSV 읽기 / 쓰기 함수
# ---------------------------------------------------------
def load_records() -> pd.DataFrame:
    """CSV 파일을 읽어서 표(DataFrame)로 돌려줍니다. 파일이 없으면 빈 표를 돌려줍니다."""
    if not DATA_FILE.exists():
        return pd.DataFrame(columns=COLUMNS)
    # utf-8-sig: 엑셀에서 열어도 한글이 깨지지 않도록 하는 인코딩
    return pd.read_csv(DATA_FILE, encoding="utf-8-sig")


def save_record(record: dict) -> None:
    """기록 한 줄을 CSV 파일 맨 아래에 추가합니다."""
    DATA_DIR.mkdir(exist_ok=True)                # data 폴더가 없으면 만듦
    row = pd.DataFrame([record], columns=COLUMNS)
    # 파일이 아직 없을 때만 제목줄(header)을 쓰고, 있으면 아래에 덧붙임(mode="a")
    write_header = not DATA_FILE.exists()
    row.to_csv(
        DATA_FILE,
        mode="a",
        header=write_header,
        index=False,
        encoding="utf-8-sig",
    )


def write_all_records(df: pd.DataFrame) -> None:
    """전체 기록을 CSV 파일에 새로 씁니다. (수정·삭제할 때 사용)"""
    DATA_DIR.mkdir(exist_ok=True)
    df[COLUMNS].to_csv(DATA_FILE, index=False, encoding="utf-8-sig")


def sorted_records(df: pd.DataFrame) -> pd.DataFrame:
    """날짜와 시간을 합쳐 '일시'를 만들고, 시간순(오래된 것이 위)으로 정렬합니다."""
    if df.empty:
        return df
    result = df.copy()
    # 날짜 + 시간 문자열을 실제 날짜·시간 값으로 바꿈 (정렬에 필요)
    result["_일시"] = pd.to_datetime(result["날짜"] + " " + result["시간"])
    result = result.sort_values("_일시").drop(columns="_일시")
    return result.reset_index(drop=True)


def make_chart_data(df: pd.DataFrame) -> pd.DataFrame:
    """그래프용 데이터: 가로축을 '일시'(날짜+시간)로 한 표를 만듭니다."""
    chart_df = df.copy()
    chart_df["일시"] = pd.to_datetime(chart_df["날짜"] + " " + chart_df["시간"])
    chart_df = chart_df.set_index("일시").sort_index()  # 가로축 = 시간
    return chart_df[list(NORMAL_RANGES.keys())]


def make_sample_records(day: date) -> list[dict]:
    """하루(0~23시, 1시간 간격) 가상 운전 기록을 만듭니다.

    - 날짜마다 같은 패턴이 나오도록 날짜를 난수 시작값(seed)으로 씁니다.
    - 낮(14시 무렵)에 부하가 높고, 새벽(2시 무렵)에 낮은 사인(sin) 곡선을 씁니다.
    - 거기에 작은 무작위 변동(노이즈)을 더해 실제 값처럼 보이게 합니다.
    """
    rng = random.Random(day.toordinal())  # 같은 날짜면 항상 같은 값이 나옴
    rows = []
    for hour in range(24):
        # load: 0(가벼운 부하) ~ 1(무거운 부하), 14시 무렵에 최고
        load = 0.5 + 0.5 * math.sin((hour - 8) / 24 * 2 * math.pi)
        rows.append(
            {
                "날짜": day.strftime("%Y-%m-%d"),
                "시간": f"{hour:02d}:00",
                "냉각수온도(℃)": round(72 + 8 * load + rng.uniform(-1.0, 1.0), 1),
                "윤활유압력(bar)": round(3.8 + 0.4 * load + rng.uniform(-0.1, 0.1), 2),
                "회전수(RPM)": round(380 + 220 * load + rng.uniform(-8, 8)),
            }
        )
    return rows


# ---------------------------------------------------------
# 2) 정상 범위 표시 / 그래프 함수
# ---------------------------------------------------------
def out_of_range_css(low: float, high: float):
    """값이 정상 범위를 벗어나면 빨간 배경을 주는 스타일 함수를 만듭니다."""
    def css(value):
        if pd.notna(value) and (value < low or value > high):
            return "background-color: #ffcccc; color: #b00020; font-weight: bold;"
        return ""
    return css


def make_line_chart(chart_df: pd.DataFrame, col: str, low: float, high: float, title: str):
    """한 항목의 시간 추이 그래프를 만듭니다.

    - 선: 파란색 / 범위를 벗어난 점: 빨간색 / 기준선(정상 범위 경계): 주황 점선
    """
    data = chart_df[[col]].reset_index()          # '일시' 열과 값 열이 생김
    data.columns = ["일시", "값"]
    data["범위밖"] = (data["값"] < low) | (data["값"] > high)

    base = alt.Chart(data).encode(
        x=alt.X("일시:T", title="시간"),
        y=alt.Y("값:Q", title=title, scale=alt.Scale(zero=False)),
    )
    line = base.mark_line(color="#1f77b4")
    points = base.mark_circle(size=60).encode(
        color=alt.Color(
            "범위밖:N",
            scale=alt.Scale(domain=[False, True], range=["#1f77b4", "red"]),
            legend=None,
        ),
    )
    rules = (
        alt.Chart(pd.DataFrame({"기준선": [low, high]}))
        .mark_rule(color="orange", strokeDash=[6, 4])
        .encode(y=alt.Y("기준선:Q", scale=alt.Scale(zero=False), axis=None))
    )
    return alt.layer(line, points, rules).properties(height=250, title=title)


# ---------------------------------------------------------
# 3) 화면 기본 설정
# ---------------------------------------------------------
st.set_page_config(page_title="기관일지 기록과 그래프", page_icon="⚙️", layout="wide")

st.title("⚙️ 기관일지 기록과 그래프")
st.caption("시간별 운전 기록을 입력하고, 표와 그래프로 확인합니다.")

# 수정/삭제 뒤에 한 번 보여줄 메시지 (st.rerun 후에도 남도록 session_state 사용)
flash_message = st.session_state.pop("flash", None)
if flash_message:
    st.success(flash_message)

# ---------------------------------------------------------
# 4) 왼쪽 메뉴(사이드바): 입력, 샘플 데이터, 정상 범위 안내
# ---------------------------------------------------------
with st.sidebar:
    st.header("📝 새 기록 입력")

    with st.form("record_form"):
        rec_date = st.date_input("날짜", value=date.today())
        rec_time = st.time_input("시간", value=time(12, 0), step=3600)  # 1시간 단위
        coolant = st.number_input(
            "냉각수 온도 (℃)", min_value=0.0, max_value=150.0, value=75.0, step=0.5
        )
        lube = st.number_input(
            "윤활유 압력 (bar)", min_value=0.0, max_value=10.0, value=4.0, step=0.1
        )
        rpm = st.number_input(
            "주기관 회전수 (RPM)", min_value=0, max_value=2000, value=500, step=10
        )
        submitted = st.form_submit_button("기록 추가")

    if submitted:
        save_record(
            {
                "날짜": rec_date.strftime("%Y-%m-%d"),
                "시간": rec_time.strftime("%H:%M"),
                "냉각수온도(℃)": coolant,
                "윤활유압력(bar)": lube,
                "회전수(RPM)": rpm,
            }
        )
        st.success("✅ 기록이 저장되었습니다!")

    st.divider()
    st.header("🧪 샘플 데이터")
    st.caption("오늘 날짜로 0~23시 가상 데이터 24건을 만듭니다.")

    if st.button("24시간 샘플 데이터 만들기", key="sample_btn", use_container_width=True):
        today_str = date.today().strftime("%Y-%m-%d")
        existing = load_records()
        already_has_today = (not existing.empty) and (existing["날짜"] == today_str).any()

        if already_has_today:
            st.warning(f"{today_str} 기록이 이미 있어서 만들지 않았습니다.")
        else:
            for row in make_sample_records(date.today()):
                save_record(row)
            st.success(f"{today_str} 샘플 24건을 만들었습니다.")

    st.divider()
    with st.expander("ℹ️ 정상 범위 (예시 값)"):
        for info in NORMAL_RANGES.values():
            st.write(f"- {info['title']}: {info['low']} ~ {info['high']}")

# ---------------------------------------------------------
# 5) 저장된 기록 불러오기 (각 기록에 고유 번호 _id 붙이기)
# ---------------------------------------------------------
all_records = load_records()
# _id: 파일 줄 순서대로 붙이는 고유 번호. 수정·삭제할 기록을 찾을 때 씁니다.
all_records["_id"] = range(len(all_records))
all_records = sorted_records(all_records)

if all_records.empty:
    st.info("아직 저장된 기록이 없습니다. 왼쪽 메뉴에서 기록을 입력하거나 샘플 데이터를 만들어 보세요.")
    st.stop()  # 기록이 없으면 아래 화면은 그리지 않음

# ---------------------------------------------------------
# 6) 날짜 선택
# ---------------------------------------------------------
date_list = sorted(all_records["날짜"].unique())
selected = st.selectbox("📅 날짜 선택", ["전체 기간"] + list(date_list))

if selected == "전체 기간":
    df = all_records
    period_label = f"전체 기간 ({date_list[0]} ~ {date_list[-1]})"
else:
    df = all_records[all_records["날짜"] == selected].reset_index(drop=True)
    period_label = selected

# ---------------------------------------------------------
# 7) 요약 카드: 항목별 최고 · 최저 · 평균
# ---------------------------------------------------------
st.subheader(f"📊 요약 · {period_label}")

summary_cols = st.columns(3)
for ui_col, (col, info) in zip(summary_cols, NORMAL_RANGES.items()):
    with ui_col:
        with st.container(border=True):
            st.markdown(f"**{info['title']}**")
            values = df[col]
            st.metric("최고", info["fmt"].format(values.max()))
            st.metric("최저", info["fmt"].format(values.min()))
            st.metric("평균", info["fmt"].format(values.mean()))

# ---------------------------------------------------------
# 8) 탭: 기록 표 / 시간 추이 그래프 / 수정·삭제
# ---------------------------------------------------------
tab_table, tab_chart, tab_edit = st.tabs(["📋 기록 표", "📈 시간 추이 그래프", "✏️ 수정·삭제"])

with tab_table:
    st.write(f"총 **{len(df)}건**의 기록")

    # 정상 범위를 벗어난 건수 세기
    problem_list = []
    for col, info in NORMAL_RANGES.items():
        count = int(((df[col] < info["low"]) | (df[col] > info["high"])).sum())
        if count > 0:
            problem_list.append(f"{info['title']} {count}건")

    if problem_list:
        st.warning("⚠️ 정상 범위를 벗어난 값: " + ", ".join(problem_list))
    else:
        st.success("✅ 모든 기록이 정상 범위 안에 있습니다.")

    # 표에는 내부 번호(_id)를 빼고 보여줌
    show_df = df.drop(columns="_id")
    # 숫자 모양 맞추기 (예: 72.9 → 72.9, 3.87 → 3.87, 500.0 → 500)
    styled = show_df.style.format({
        "냉각수온도(℃)": "{:.1f}",
        "윤활유압력(bar)": "{:.2f}",
        "회전수(RPM)": "{:.0f}",
    })
    for col, info in NORMAL_RANGES.items():
        styled = styled.map(out_of_range_css(info["low"], info["high"]), subset=[col])
    st.dataframe(styled, hide_index=True)

with tab_chart:
    st.caption("주황 점선 = 정상 범위 경계 / 빨간 점 = 정상 범위를 벗어난 값")
    chart_df = make_chart_data(df)
    for col, info in NORMAL_RANGES.items():
        chart = make_line_chart(chart_df, col, info["low"], info["high"], info["title"])
        st.altair_chart(chart)

with tab_edit:
    st.write("수정하거나 삭제할 기록을 고르세요. (전체 기록 대상)")

    # 고유 번호 → 기록 한 줄 찾아보기표
    records_by_id = {int(r["_id"]): r for _, r in all_records.iterrows()}

    def label_of(rid: int) -> str:
        """선택 상자에 보여줄 글자 만들기"""
        r = records_by_id[rid]
        return (
            f"{r['날짜']} {r['시간']} | 냉각수 {r['냉각수온도(℃)']}℃ · "
            f"윤활유 {r['윤활유압력(bar)']} bar · 회전수 {int(r['회전수(RPM)'])} RPM"
        )

    chosen = st.selectbox(
        "✏️ 기록 선택", list(records_by_id.keys()), format_func=label_of, key="edit_target"
    )
    rec = records_by_id[chosen]

    # 선택한 기록의 값을 미리 채운 입력 폼
    # key에 기록 번호를 넣어서, 다른 기록을 고르면 입력칸이 새 값으로 바뀌게 함
    with st.form(f"edit_form_{chosen}"):
        e1, e2 = st.columns(2)
        with e1:
            e_date = st.date_input(
                "날짜", value=date.fromisoformat(rec["날짜"]), key=f"e_date_{chosen}"
            )
            e_time = st.time_input(
                "시간",
                value=datetime.strptime(rec["시간"], "%H:%M").time(),
                step=3600,
                key=f"e_time_{chosen}",
            )
            e_cool = st.number_input(
                "냉각수 온도 (℃)", min_value=0.0, max_value=150.0,
                value=float(rec["냉각수온도(℃)"]), step=0.5, key=f"e_cool_{chosen}",
            )
        with e2:
            e_lube = st.number_input(
                "윤활유 압력 (bar)", min_value=0.0, max_value=10.0,
                value=float(rec["윤활유압력(bar)"]), step=0.1, key=f"e_lube_{chosen}",
            )
            e_rpm = st.number_input(
                "주기관 회전수 (RPM)", min_value=0, max_value=2000,
                value=int(rec["회전수(RPM)"]), step=10, key=f"e_rpm_{chosen}",
            )
        save_clicked = st.form_submit_button("💾 수정 저장")

    if save_clicked:
        raw = all_records.copy()
        mask = raw["_id"] == chosen                      # 고른 기록의 줄만 선택
        raw.loc[mask, "날짜"] = e_date.strftime("%Y-%m-%d")
        raw.loc[mask, "시간"] = e_time.strftime("%H:%M")
        raw.loc[mask, "냉각수온도(℃)"] = e_cool
        raw.loc[mask, "윤활유압력(bar)"] = e_lube
        raw.loc[mask, "회전수(RPM)"] = e_rpm
        write_all_records(raw)                           # _id 열은 저장하지 않음
        st.session_state["flash"] = "✅ 기록을 수정했습니다."
        st.rerun()                                       # 화면 전체를 새 데이터로 다시 그림

    st.divider()
    st.markdown("**🗑️ 이 기록 삭제**")
    confirm = st.checkbox("이 기록을 삭제하는 것을 확인합니다", key=f"del_confirm_{chosen}")
    if st.button("삭제", disabled=not confirm, key=f"del_btn_{chosen}", type="primary"):
        remaining = all_records[all_records["_id"] != chosen]
        write_all_records(remaining)
        st.session_state["flash"] = "🗑️ 기록을 삭제했습니다."
        st.rerun()
