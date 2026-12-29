"""Recover the exact setter used by archived pre-enum-validation host runs."""
import hashlib

CARDS_PATH = "src/ls_prepost_mcp/domain/model/cards.py"
BEFORE = "c8da1f79cf89d76ccd6921d0da5b95feaa04f37fff1d67392d144527d3c2daed"
AFTER = "3d2109febd814e51fa7c4efcad9d65c910b16759b35a0eff371f420981905fec"
WRAPPED_SETTER = b'''            try:
                setattr(card, key, value)
            except Exception as error:
                # PyDYNA 0.12.1 enum setters raise bare Exception. Preserve the
                # usual failed-edit receipt without masking unrelated SDK faults.
                if type(error) is not Exception or not str(error).startswith(f"{key} must be "):
                    raise
                raise FieldError(f"{keyword}.{key}: {error}") from error'''


def before_enum_setter(path):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == AFTER and raw.count(WRAPPED_SETTER) == 1
    original = raw.replace(WRAPPED_SETTER, b"            setattr(card, key, value)")
    assert hashlib.sha256(original).hexdigest() == BEFORE
    return original
