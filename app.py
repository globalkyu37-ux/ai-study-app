import json
import streamlit as st
from google import genai
from google.genai import types

# 모바일 최적화 화면 설정
st.set_page_config(page_title="AI 공부 튜터", page_icon="📚", layout="centered")
st.title("📚 AI 공부 튜터")

# 서버에 저장된 API 키 불러오기
if "GEMINI_API_KEY" not in st.secrets:
    st.error("관리자가 아직 Gemini API 키를 설정하지 않았습니다.")
    st.stop()

client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
with st.expander("사용 가능한 모델 목록 확인"):
    st.write([m.name for m in client.models.list()])
MODEL_ID = "models/gemini-2.5-flash-lite"

# 상태 초기화
for key, default in {
    "file_bytes": None,
    "file_mime": None,
    "quiz": [],
    "wrong_questions": [],
    "submitted": False,
    "chat_history": [],
    "scores": [],
}.items():
    if key not in st.session_state:
        st.session_state[key] = default

# --- 상단 학습 이해도(진행률) 표시 ---
if st.session_state.scores:
    latest = st.session_state.scores[-1]
    prev = st.session_state.scores[-2] if len(st.session_state.scores) > 1 else None
    st.metric(
        label=f"📊 현재 학습 이해도 (총 {len(st.session_state.scores)}회 응시)",
        value=f"{latest:.0f}%",
        delta=f"{latest - prev:+.0f}%" if prev is not None else None,
    )
    st.progress(int(latest))
else:
    st.caption("📊 퀴즈를 풀면 이곳에 학습 이해도가 표시됩니다.")
    st.progress(0)

st.divider()

# --- 퀴즈 생성 함수 ---
def generate_quiz(file_bytes: bytes, mime_type: str, focus_topics: str = ""):
    focus_msg = f"특히 다음 취약 개념 중심으로 새로운 응용 문제를 출제해줘: {focus_topics}" if focus_topics else ""
    prompt = f"""
    첨부된 학습 자료의 핵심 내용을 점검할 4지선다 객관식 문제 5개를 만들어줘.
    {focus_msg}
    반드시 아래 JSON 배열 형식으로만 응답해:
    [
      {{
        "question": "문제 내용",
        "options": ["보기1", "보기2", "보기3", "보기4"],
        "answer": "정답 보기(options 중 하나와 정확히 일치)",
        "concept": "핵심 개념 키워드",
        "explanation": "간단한 해설"
      }}
    ]
    """
    file_part = types.Part.from_bytes(data=file_bytes, mime_type=mime_type)
    response = client.models.generate_content(
        model=MODEL_ID,
        contents=[prompt, file_part],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    return json.loads(response.text)

# ==========================================
# 1단계: 공부 파일 올리기 (PDF, TXT, 사진)
# ==========================================
st.subheader("1️⃣ 공부한 자료 올리기")
uploaded_file = st.file_uploader(
    "PDF, 텍스트 파일 또는 필기 사진을 선택하세요",
    type=["pdf", "txt", "png", "jpg", "jpeg"],
)

if uploaded_file and st.button("📝 핵심 퀴즈 생성하기", use_container_width=True):
    with st.spinner("자료를 분석해 핵심 퀴즈를 만드는 중입니다..."):
        st.session_state.file_bytes = uploaded_file.getvalue()
        st.session_state.file_mime = uploaded_file.type or "text/plain"
        st.session_state.quiz = generate_quiz(st.session_state.file_bytes, st.session_state.file_mime)
        st.session_state.submitted = False
        st.session_state.wrong_questions = []
        st.session_state.chat_history = []
        st.rerun()

# ==========================================
# 2단계: 퀴즈 풀기 & 채점
# ==========================================
if st.session_state.quiz:
    st.divider()
    st.subheader("2️⃣ 핵심 퀴즈 풀기")

    user_answers = {}
    for idx, q in enumerate(st.session_state.quiz):
        st.markdown(f"**Q{idx+1}. {q['question']}**")
        user_answers[idx] = st.radio(
            f"문제 {idx+1}",
            q["options"],
            key=f"q_{len(st.session_state.scores)}_{idx}",
            label_visibility="collapsed",
        )
        st.write("")

    if st.button("✅ 채점하기", type="primary", use_container_width=True):
        wrong = []
        correct = 0
        for idx, q in enumerate(st.session_state.quiz):
            if user_answers[idx] == q["answer"]:
                correct += 1
            else:
                wrong.append({**q, "user_answer": user_answers[idx]})

        score = (correct / len(st.session_state.quiz)) * 100
        st.session_state.scores.append(score)
        st.session_state.wrong_questions = wrong
        st.session_state.submitted = True
        st.rerun()

# ==========================================
# 3단계: 오답 복습 & Gemini 질문 / 예제 생성
# ==========================================
if st.session_state.submitted:
    st.divider()
    latest = st.session_state.scores[-1]

    if not st.session_state.wrong_questions:
        st.balloons()
        st.success(f"🎉 완벽합니다! {latest:.0f}점으로 모든 핵심 개념을 이해했습니다.")
    else:
        st.warning(f"점수: {latest:.0f}점 — 틀린 {len(st.session_state.wrong_questions)}문제를 복습해 봅시다.")

        for i, w in enumerate(st.session_state.wrong_questions):
            with st.expander(f"❌ Q. {w['question']} ({w['concept']})"):
                st.write(f"- **내 답:** {w['user_answer']}")
                st.write(f"- **정답:** {w['answer']}")
                st.write(f"- **해설:** {w['explanation']}")

                if st.button(f"💡 '{w['concept']}' 개념 설명 & 새 예제 받기", key=f"ex_{i}", use_container_width=True):
                    with st.spinner("맞춤 개념과 예제를 만들고 있습니다..."):
                        prompt = f"""
                        학생이 '{w['concept']}' 개념 문제를 틀렸어.
                        1) 이 개념을 쉽게 이해할 수 있도록 핵심만 설명하고,
                        2) 개념을 직접 적용해 볼 수 있는 새로운 연습 예제 1개와 풀이를 만들어줘.
                        """
                        res = client.models.generate_content(model=MODEL_ID, contents=prompt)
                        st.markdown(res.text)

        st.subheader("💬 이해 안 되는 부분 질문하기")
        for msg in st.session_state.chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        if user_q := st.chat_input("헷갈리는 개념이나 문제를 물어보세요..."):
            st.session_state.chat_history.append({"role": "user", "content": user_q})
            with st.chat_message("user"):
                st.markdown(user_q)

            weak_concepts = ", ".join(w["concept"] for w in st.session_state.wrong_questions)
            tutor_prompt = f"""
            너는 친절한 AI 학습 튜터야. 학생이 틀린 개념은 [{weak_concepts}]이고, 질문은 "{user_q}"야.
            첨부된 학습 자료의 맥락에 맞춰 쉽게 설명하고, 개념을 적용할 수 있는 짧은 예제도 함께 제시해 줘.
            """
            file_part = types.Part.from_bytes(data=st.session_state.file_bytes, mime_type=st.session_state.file_mime)
            with st.chat_message("assistant"):
                with st.spinner("답변을 작성 중입니다..."):
                    res = client.models.generate_content(model=MODEL_ID, contents=[tutor_prompt, file_part])
                    st.markdown(res.text)
                    st.session_state.chat_history.append({"role": "assistant", "content": res.text})

    # ==========================================
    # 4단계: 취약 개념 중심 재시험
    # ==========================================
    st.divider()
    if st.button("🔄 취약 개념 중심으로 재시험 보기", use_container_width=True):
        with st.spinner("재시험 문제를 출제하는 중입니다..."):
            weak_topics = ", ".join(w["concept"] for w in st.session_state.wrong_questions)
            st.session_state.quiz = generate_quiz(
                st.session_state.file_bytes,
                st.session_state.file_mime,
                focus_topics=weak_topics,
            )
            st.session_state.submitted = False
            st.session_state.wrong_questions = []
            st.rerun()
