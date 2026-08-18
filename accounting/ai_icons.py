"""Bootstrap Icons mapping for AI Accounting Advisor FAB."""

from accounting.models import AI_ADVISOR_ICON_CHOICES

# slug -> bootstrap-icons class (None = text "AI")
AI_ADVISOR_ICON_BOOTSTRAP = {
    'ai': None,
    'robot': 'bi-robot',
    'cpu': 'bi-cpu-fill',
    'stars': 'bi-stars',
    'sparkles': 'bi-stars',  # legacy
    'lightning': 'bi-lightning-charge-fill',
    'magic': 'bi-magic',
    'nodes': 'bi-diagram-3-fill',
    'brain': 'bi-bezier2',
    'chat': 'bi-chat-dots-fill',
    'calculator': 'bi-calculator-fill',
    'gem': 'bi-gem',
    'scan': 'bi-file-earmark-text',
    'shield': 'bi-shield-check',
    'graph': 'bi-graph-up-arrow',
}

AI_ADVISOR_ICON_LABELS_TH = {
    'ai': 'สัญลักษณ์ AI',
    'robot': 'หุ่นยนต์',
    'cpu': 'ชิป AI',
    'stars': 'ดาว / Sparkles',
    'sparkles': 'Sparkles',
    'lightning': 'สายฟ้า AI',
    'magic': 'ผู้ช่วยอัจฉริยะ',
    'nodes': 'โครงข่าย Neural',
    'brain': 'สมอง / Neural',
    'chat': 'แชทผู้ช่วย',
    'calculator': 'เครื่องคิดเลข',
    'gem': 'Premium Advisor',
    'scan': 'สแกนเอกสาร',
    'shield': 'ที่ปรึกษาเชื่อถือได้',
    'graph': 'วิเคราะห์บัญชี',
}


def get_ai_advisor_bootstrap_icon(icon_key: str) -> str | None:
    key = (icon_key or 'ai').strip() or 'ai'
    return AI_ADVISOR_ICON_BOOTSTRAP.get(key, AI_ADVISOR_ICON_BOOTSTRAP.get('ai'))


def ai_advisor_icon_options():
    """Choices for settings picker: (key, th_label, bi_class|None)."""
    return [
        (key, AI_ADVISOR_ICON_LABELS_TH.get(key, _label), get_ai_advisor_bootstrap_icon(key))
        for key, _label in AI_ADVISOR_ICON_CHOICES
    ]
