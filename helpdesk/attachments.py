from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ValidationError

SIGNATURES = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}


def attachment_path(instance, filename):
    return f"chamados/{instance.ticket_id}/{uuid4().hex}{Path(filename).suffix.lower()}"


def validate_upload(upload):
    if upload.size > 5 * 1024 * 1024 or not upload.size:
        raise ValidationError("O arquivo deve ter entre 1 byte e 5 MB.")
    extension = Path(upload.name).suffix.lower()
    if extension not in SIGNATURES and extension != ".txt":
        raise ValidationError("Formatos aceitos: PDF, PNG, JPEG e TXT.")
    content = upload.read() if extension == ".txt" else upload.read(8)
    upload.seek(0)
    if extension == ".txt":
        try:
            if b"\0" in content:
                raise UnicodeError
            content.decode("utf-8")
        except UnicodeError as exc:
            raise ValidationError("O arquivo TXT deve estar em UTF-8.") from exc
    elif not content.startswith(SIGNATURES[extension]):
        raise ValidationError("O conteúdo não corresponde ao formato do arquivo.")
