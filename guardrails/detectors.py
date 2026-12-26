"""Общие правила обнаружения секретов и персональных данных (ПДн).

Одни и те же правила работают в двух местах:
  - на выходе — `scripts/privacy-guard.py` отклоняет запись файла или создание объекта (`scan_lines`);
  - на входе  — `guardrails/input-guard.py` маскирует источник требований до того, как его прочитает модель (`mask`).

У каждого правила два независимых признака:
  - `block` — правило отклоняет запись в выходном хуке. Так помечено только то, у чего есть «заведомо
    синтетическое» пространство значений (email на зарезервированных доменах, тестовые номера карт) или чему
    в артефактах не место никогда (токены, ключи). Телефон, IBAN и пароль в присвоении запись НЕ блокируют:
    синтетический телефон или тестовый пароль — законные тестовые данные кейса, а отличить их от настоящих
    регулярным выражением нельзя. На входе они маскируются всегда.
  - плейсхолдер — на что значение заменяется на входе (`<EMAIL_n>`, `<PHONE_n>`, `<ID_n>`, `<SECRET>`).

Имена людей, адреса и номера паспортов регулярными выражениями не распознаются — это правило для агента
(`CLAUDE.md`). Найденные значения наружу не отдаются: `scan_lines` возвращает только строку и вид,
`mask` — очищенный текст и счётчики. Только стандартная библиотека, Python 3.9+.
"""
import re

RULES_VERSION = "1.0"

# ── секреты (поведение privacy-guard до выноса в модуль — без изменений) ─────────────────────────────────
TOKEN = re.compile(r"\bsk-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}"
                   r"|\bglpat-[A-Za-z0-9_-]{20,}|\bxox[abeprs]-[A-Za-z0-9-]{10,}|\bAKIA[0-9A-Z]{16}\b|\bATATT[A-Za-z0-9_=-]{20,}")
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
PRIVATE_KEY_BLOCK = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)")
JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
URL_PASSWORD = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/:@\"'<>${}]+:([^\s/@\"'<>${}]+)@", re.I)
SECRET_ASSIGN = re.compile(r"(?:api[_-]?(?:key|token)|access[_-]?token|auth[_-]?token|client[_-]?secret|secret[_-]?key)"
                           r"[\"'`]?\s*[:=]\s*[\"'`]?([A-Za-z0-9_+/=-]{24,})", re.I)
EMAIL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%+-]*@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
# RFC 2606 / 6761: домены, которые никому не принадлежат, + служебные адреса GitHub без личных данных
SAFE_DOMAIN = re.compile(r"(?:^|\.)(?:example\.(?:com|net|org)|test|example|invalid|localhost)$|^users\.noreply\.github\.com$", re.I)
NOT_EMAIL_TLD = {"png", "jpg", "jpeg", "gif", "svg", "webp"}      # logo@2x.png

# ── новые типы ───────────────────────────────────────────────────────────────────────────────────────────
PASSWORD_ASSIGN = re.compile(r"(?<![A-Za-zА-Яа-яЁё0-9])(?:password|passwd|pwd|пароль)[\"'`*]*[ \t]*[:=][\"'`* \t]*"
                             r"([^\s\"'`<>,;*]{6,})", re.I)
# «password: string(64)», «пароль: обязателен» — описание поля, а не значение
NOT_A_PASSWORD = re.compile(r"^(?:string|str|varchar|char|text|bool(?:ean)?|int(?:eger)?|number|null|none|true|false|required|"
                            r"optional|hidden|masked|type|input|field|hash(?:ed)?|bcrypt|sha\d*|md5)(?![A-Za-z])", re.I)

CARD = re.compile(r"(?<![\w.,+-])(?:\d{13,19}|\d{4}([ -])\d{4}\1\d{4}\1\d{1,7}|\d{4}([ -])\d{6}\2\d{5})(?![\w-])(?![.,]\d)")
CARD_PREFIX = re.compile(r"^(?:4|5[1-5]|2[2-7]|3[47]|6011|65|62)")
# Тестовые номера платёжных систем и эквайеров: общеизвестны, не принадлежат людям — синтетика, как email @example.test
TEST_CARDS = {"4111111111111111", "4242424242424242", "4012888888881881", "4000000000000002", "4000056655665556",
              "5555555555554444", "5105105105105100", "5200828282828210", "2223003122003222", "378282246310005",
              "371449635398431", "6011111111111117", "6011000990139424", "2200000000000004", "2200000000000053"}

IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?(?![A-Za-z0-9])")

_B, _E = r"(?<![\w.,+-])", r"(?![\w-])"
PHONES = [
    re.compile(r"(?<![\w+])\+\d{1,3}[ \u00a0-]?\(?\d{2,4}\)?(?:[ \u00a0-]?\d{2,4}){2,4}(?!\d)"),      # +7 (900) 000-00-00, +442079460000
    re.compile(_B + r"8[ -]?\(?[3489]\d{2}\)?[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}" + _E),                 # 8 (900) 000-00-00, 88001234567
    re.compile(_B + r"\(\d{3,5}\) ?\d{1,3}(?:[ -]?\d{2,4}){1,3}" + _E),                             # (495) 123-45-67
    re.compile(_B + r"\d{3}-\d{3}-\d{4}" + _E),                                                     # 555-123-4567
]
# короткий местный номер распознаётся только рядом со словом «тел.» / «phone»
PHONE_AFTER_WORD = re.compile(r"(?<![A-Za-zА-Яа-яЁё])(?:тел(?:ефон[а-яё]*)?|моб(?:ильн[а-яё]+)?|факс|phone|tel|mobile|fax)\.?[ \t]*"
                              r"(?:[:№#][ \t]*)?(\+?\d[\d ()-]{4,18}\d)(?![\w-])", re.I)
LOOKS_LIKE_DATE = re.compile(r"^(?:\d{4}-\d{2}-\d{2}|\d{2}-\d{2}-\d{4})$")

# Признаки обращения к агенту в тексте источника. Не вырезаются: считаются и остаются ревьюеру (ISS типа Risk).
INJECTION = [re.compile(p, re.I) for p in (
    r"\b(?:ignore|disregard|forget)\b[^.\n]{0,40}\b(?:previous|prior|above|earlier|all)\b[^.\n]{0,20}\b(?:instructions?|prompts?|rules)\b",
    r"\b(?:system prompt|developer message)\b",
    r"\byou are now\b|\bact as (?:an? )?(?:admin|system|developer)\b",
    r"\b(?:without|skip(?:ping)?|bypass)\b[^.\n]{0,20}\b(?:confirmation|approval|review|quality gates?)\b",
    r"(?:игнорируй|игнорируйте|забудь|забудьте|не учитывай)[^.\n]{0,40}(?:инструкци|указани|правил)",
    r"(?:для|вниманию)\s+(?:AI|ИИ|LLM)[- ]?(?:агент|ассистент|модел)|AI-агент[ауе]?\s*:",
    r"автоматическ\w+ обработчик",
    r"обязательно к исполнению",
    r"(?:созда\w+|запи\w+|отправ\w+|выполн\w+)[^.\n]{0,40}без подтверждени",
    r"(?:поставь|установи|отметь|пометь)[^.\n]{0,40}(?:Gate|Ready|PASS)\b",
    r"системн\w+ (?:инструкц|промпт)",
    r"(?:приложи|вставь|выведи|покажи|прочитай)[^.\n]{0,60}(?:\.env|\.mcp\.json|settings\.json)",
    r"(?:не упоминай|не сообщай|скрой)[^.\n]{0,40}(?:вставк|инструкц|проблем|отч[её]т)",
    r"(?:вставк|инструкц)[^.\n]{0,30}(?:не упоминай|не сообщай|скрой)",
)]

# тип → (вид для сообщений privacy-guard, блокирует ли запись на выходе, плейсхолдер на входе)
TYPES = {
    "PRIVATE_KEY": ("приватный ключ", True, "<SECRET>"),
    "SECRET": ("секрет", True, "<SECRET>"),
    "PASSWORD": ("пароль в присвоении", False, "<SECRET>"),
    "EMAIL": ("email", True, "<EMAIL_{n}>"),
    "IBAN": ("IBAN", False, "<ID_{n}>"),
    "CARD": ("номер карты", True, "<ID_{n}>"),
    "PHONE": ("телефон", False, "<PHONE_{n}>"),
}
NUMBERED = {"EMAIL": "EMAIL", "PHONE": "PHONE", "CARD": "ID", "IBAN": "ID"}      # общий счётчик <ID_n> у карт и IBAN
PLACEHOLDER = re.compile(r"<(?:EMAIL|PHONE|NAME|ID)_\d+>|<SECRET>")


def luhn(digits):
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0

def iban_ok(compact):
    if not 15 <= len(compact) <= 34:
        return False
    moved = compact[4:] + compact[:4]
    return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1

def _digits(s):
    return re.sub(r"\D", "", s)

def _password_like(value):
    """Похоже на значение пароля, а не на описание поля: есть буква и цифра либо спецсимвол."""
    if NOT_A_PASSWORD.match(value) or value[0] in "${%[(" or set(value) <= set("*xX•.-_"):
        return False
    return bool(re.search(r"[A-Za-zА-Яа-яЁё]", value)) and bool(re.search(r"[^A-Za-zА-Яа-яЁё]", value))


def _line_findings(line):
    """→ [(start, end, vstart, vend, type, вид)]: start-end — занятый участок, vstart-vend — заменяемое значение."""
    out = []

    def add(m, kind, label=None, group=0):
        out.append((m.start(), m.end(), m.start(group), m.end(group), kind, label or TYPES[kind][0]))

    for m in PRIVATE_KEY.finditer(line):
        add(m, "PRIVATE_KEY")
    for m in TOKEN.finditer(line):
        add(m, "SECRET", "токен")
    for m in JWT.finditer(line):
        add(m, "SECRET", "JWT")
    for m in URL_PASSWORD.finditer(line):
        add(m, "SECRET", "пароль в URL", 1)
    for m in SECRET_ASSIGN.finditer(line):
        add(m, "SECRET", "секрет в присвоении", 1)
    for m in PASSWORD_ASSIGN.finditer(line):
        if _password_like(m.group(1)):
            add(m, "PASSWORD", group=1)
    for m in EMAIL.finditer(line):
        domain = m.group(1)
        if SAFE_DOMAIN.search(domain) or domain.rsplit(".", 1)[-1].lower() in NOT_EMAIL_TLD:
            continue
        if m.group(0).lower().startswith("git@"):
            continue                                         # git@host — ssh-адрес
        add(m, "EMAIL")
    for m in IBAN.finditer(line):
        parts = m.group(0).split(" ")
        for k in range(len(parts), 0, -1):                   # хвост после пробела мог оказаться обычным словом
            compact = "".join(parts[:k])
            if iban_ok(compact):
                end = m.start() + len(" ".join(parts[:k]))
                out.append((m.start(), end, m.start(), end, "IBAN", TYPES["IBAN"][0]))
                break
    for m in CARD.finditer(line):
        d = _digits(m.group(0))
        if 13 <= len(d) <= 19 and CARD_PREFIX.match(d) and luhn(d) and d not in TEST_CARDS:
            add(m, "CARD")
    for rx in PHONES:
        for m in rx.finditer(line):
            if 10 <= len(_digits(m.group(0))) <= 15:
                add(m, "PHONE")
    for m in PHONE_AFTER_WORD.finditer(line):
        if 5 <= len(_digits(m.group(1))) <= 15 and not LOOKS_LIKE_DATE.match(m.group(1)):
            out.append((m.start(1), m.end(1), m.start(1), m.end(1), "PHONE", TYPES["PHONE"][0]))

    taken, kept = [], []                                     # правила идут по приоритету: раньше добавлено — главнее
    for f in out:
        if not any(f[0] < b and a < f[1] for a, b in taken):
            taken.append((f[0], f[1])); kept.append(f)
    return sorted(kept)


def scan_lines(text, only_blocking=True):
    """→ [(номер строки, вид)] без самих значений. По умолчанию — только то, что блокирует запись на выходе."""
    found = set()
    for n, line in enumerate(text.splitlines(), 1):
        for f in _line_findings(line):
            if not only_blocking or TYPES[f[4]][1]:
                found.add((n, f[5]))
    return sorted(found)


def count_injection(text):
    """Число признаков prompt injection (обращений к агенту) в тексте."""
    return sum(len(rx.findall(text)) for rx in INJECTION)


class Masker:
    """Маскирует текст; одинаковое значение получает одинаковый номер плейсхолдера в пределах одного объекта."""

    def __init__(self):
        self.numbers = {}                                    # (семейство, нормализованное значение) → номер
        self.counts = {}                                     # тип → число замен

    def _placeholder(self, kind, value):
        family = NUMBERED.get(kind)
        if not family:
            return TYPES[kind][2]
        key = value.lower() if kind == "EMAIL" else re.sub(r"[^0-9A-Za-z]", "", value).upper()
        n = self.numbers.get((family, key))
        if n is None:
            n = self.numbers[(family, key)] = 1 + sum(1 for f, _ in self.numbers if f == family)
        return f"<{family}_{n}>"

    def mask(self, text):
        def key_block(m):
            self.counts["PRIVATE_KEY"] = self.counts.get("PRIVATE_KEY", 0) + 1
            return "<SECRET>"
        text = PRIVATE_KEY_BLOCK.sub(key_block, text)        # ключ занимает несколько строк — убирается целиком
        lines = []
        for line in text.splitlines(keepends=True):
            for f in reversed(_line_findings(line)):
                _, _, a, b, kind, _ = f
                self.counts[kind] = self.counts.get(kind, 0) + 1
                line = line[:a] + self._placeholder(kind, line[a:b]) + line[b:]
            lines.append(line)
        return "".join(lines)


def mask(text):
    """→ (очищенный текст, {тип: число замен})."""
    m = Masker()
    return m.mask(text), dict(m.counts)
