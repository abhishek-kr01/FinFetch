import asyncio
import base64
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from time import monotonic
from typing import cast
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from google.genai import types
from httpx import Response
from openpyxl import Workbook  # type: ignore[import-untyped]
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from pydantic import ValidationError
from pypdf import PdfWriter
from pypdf.actions import JavaScript
from sqlalchemy import select, update
from test_ai import client_for
from test_comparison import settings as settings
from test_identity import address, csrf, send, verified_account

from finfetch.ai import attachments, provider
from finfetch.ai.attachment_contracts import MAX_FILE, Selection
from finfetch.ai.attachment_parser import Rejected, parse
from finfetch.ai.models import Attachment, Run
from finfetch.db import Database
from finfetch.identity.models import Account
from finfetch.identity.purge import purge_accounts
from finfetch.identity.service import IdentityError, queue_deletion
from finfetch.settings import Settings


def pdf(pages: int = 2, password: str | None = None) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    if password:
        writer.encrypt(password)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def workbook() -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Revenue"
    sheet.append(["Quarter", "USD"])
    sheet.append(["Q1", 12.1])
    sheet.append(["Q2", 0.2])
    sheet.append(["formula", "=10+10"])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def word() -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Synthetic revenue 420</w:t></w:r></w:p></w:body></w:document>',
        )
    return buffer.getvalue()


def picture(format: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (60, 50), color="white").save(buffer, format=format)
    return buffer.getvalue()


def test_parser_exact_values_scope_native_parts_and_formats() -> None:
    csv = b"Quarter,USD\nQ1,0.1\nQ2,0.2\nQ3,9999999999999999.123456789012\n"
    scope = {"sheet": "CSV", "cell_range": "B2:B4"}
    result = parse(csv, "csv", scope)
    assert "9999999999999999.423456789012" in result["summary"]
    assert "B4: 9999999999999999.123456789012" in result["text"]
    assert attachments.native_part(result).text
    xlsx = workbook()
    assert parse(xlsx, "xlsx", None)["details"]["sheets"] == [
        {"name": "Revenue", "rows": 4, "columns": 2}
    ]
    values = parse(xlsx, "xlsx", {"sheet": "Revenue", "cell_range": "B2:B4"})
    assert "sum 12.3 (2 numeric cells)" in values["summary"]
    assert "=10+10" not in values["text"]
    exact_file = io.BytesIO()
    with (
        ZipFile(io.BytesIO(xlsx)) as original,
        ZipFile(exact_file, "w", ZIP_DEFLATED) as edited,
    ):
        for name in original.namelist():
            content = original.read(name)
            if name == "xl/worksheets/sheet1.xml":
                content = content.replace(
                    b"<v>12.1</v>", b"<v>9999999999999999.123456789012</v>"
                )
            edited.writestr(name, content)
    exact = parse(
        exact_file.getvalue(), "xlsx", {"sheet": "Revenue", "cell_range": "B2:B3"}
    )
    assert "9999999999999999.123456789012" in exact["text"]
    assert "sum 9999999999999999.323456789012" in exact["summary"]
    assert parse(pdf(), "pdf", None)["details"]["pages"] == 2
    selected = parse(pdf(), "pdf", {"page_from": 2, "page_to": 2})
    assert "pages 2-2" in selected["summary"]
    assert "requires authorized Gemini inference" in selected["summary"]
    part = attachments.native_part(selected)
    assert part.inline_data and part.inline_data.mime_type == "application/pdf"
    from pypdf import PdfReader

    assert len(PdfReader(io.BytesIO(part.inline_data.data or b"")).pages) == 1
    for extension, image_format in (("png", "PNG"), ("jpg", "JPEG")):
        source = picture(image_format)
        assert parse(source, extension, None)["details"]["width"] == 60
        native = attachments.native_part(parse(source, extension, {}))
        assert native.inline_data and native.inline_data.mime_type == (
            "image/png" if extension == "png" else "image/jpeg"
        )
    assert "420" in parse(word(), "docx", {})["summary"]
    assert "Synthetic" in parse(b"Synthetic sample\nNo real data", "txt", {})["text"]
    metadata = PngInfo()
    metadata.add_text("private", "synthetic metadata")
    image_buffer = io.BytesIO()
    Image.new("RGB", (8, 8)).save(image_buffer, format="PNG", pnginfo=metadata)
    sanitized = parse(image_buffer.getvalue(), "png", None)
    with Image.open(io.BytesIO(base64.b64decode(sanitized["media"]))) as image:
        assert "private" not in image.info


def test_parser_rejects_unsafe_and_excessive_inputs() -> None:
    with pytest.raises(Rejected):
        parse(b"not a PDF", "pdf", None)
    with pytest.raises(Rejected):
        parse(pdf(password="fixture"), "pdf", None)
    with pytest.raises(Rejected):
        parse(pdf(21), "pdf", {"page_from": 1, "page_to": 21})
    with pytest.raises(Rejected):
        parse(pdf(), "txt", None)
    with pytest.raises(Rejected):
        parse(b"x" * (MAX_FILE + 1), "txt", None)
    with pytest.raises(Rejected):
        parse(b"1,2\n", "csv", {"sheet": "CSV", "cell_range": "A1:B2"})
    bomb = io.BytesIO()
    with ZipFile(bomb, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "x" * 1_000_000)
    with pytest.raises(Rejected):
        parse(bomb.getvalue(), "docx", None)
    with pytest.raises(ValidationError):
        Selection(file_id=uuid4(), page_from=1, page_to=21)
    with pytest.raises(IdentityError):
        attachments.filename_and_format("../../fake.pdf")
    active = PdfWriter()
    active.add_blank_page(width=100, height=100)
    active.add_open_action(JavaScript("app.alert('synthetic');"))
    buffer = io.BytesIO()
    active.write(buffer)
    with pytest.raises(Rejected):
        parse(buffer.getvalue(), "pdf", None)


def test_parser_worker_timeout_and_environment_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    worker = tmp_path / "worker.py"
    monkeypatch.setenv("FINFETCH_TEST_PRIVATE_MARKER", "synthetic marker")
    monkeypatch.setattr(attachments, "PARSER", worker)
    worker.write_text(
        "import os, json\nprint(json.dumps({'isolated':'FINFETCH_TEST_PRIVATE_MARKER' not in os.environ}))\n",
        encoding="utf-8",
    )
    assert asyncio.run(attachments.parse(b"synthetic", "txt")) == {"isolated": True}
    worker.write_text("import time\ntime.sleep(10)\n", encoding="utf-8")
    monkeypatch.setattr(attachments, "PARSER_TIMEOUT", 0.1)
    started = monotonic()
    with pytest.raises(IdentityError):
        asyncio.run(attachments.parse(b"synthetic", "txt"))
    assert monotonic() - started < 5


def test_native_probe_uses_only_fixed_parts_and_bounded_reservation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings.model_validate(
        {"database_url": "postgresql+asyncpg://localhost/unused"}
    )
    database = Database(settings.database)
    reserved = []

    async def reserve(
        config: Settings, db: Database, requests: int, tokens: int
    ) -> None:
        assert config is settings and db is database
        reserved.append((requests, tokens))

    class FakeModels:
        async def generate_content(
            self,
            *,
            model: str,
            contents: list[types.Content],
            config: types.GenerateContentConfig,
        ) -> types.GenerateContentResponse:
            assert model == "gemini-3.1-flash-lite"
            assert (
                config.automatic_function_calling
                and config.automatic_function_calling.disable
            )
            assert len(contents) == 1 and contents[0].parts
            first, second, third, question = contents[0].parts
            assert (
                first.inline_data and first.inline_data.mime_type == "application/pdf"
            )
            assert second.inline_data and second.inline_data.mime_type == "image/png"
            assert third.text == "A1: 12.10\nA2: 0.20"
            assert question.text and "fictional" in question.text
            return types.GenerateContentResponse(
                candidates=[
                    types.Candidate(
                        content=types.Content(
                            role="model",
                            parts=[
                                types.Part(
                                    text='{"pages":1,"color":"red","total":"12.30"}'
                                )
                            ],
                        )
                    )
                ]
            )

    class FakeAsync:
        models = FakeModels()

        async def __aenter__(self) -> "FakeAsync":
            return self

        async def __aexit__(self, *_: object) -> None:
            pass

    class FakeClient:
        aio = FakeAsync()

    monkeypatch.setattr(provider, "reserve_probe", reserve)
    monkeypatch.setattr(provider, "client_for", lambda _: FakeClient())

    async def scenario() -> None:
        try:
            assert await provider.multimodal_probe(settings, database)
            assert reserved == [(1, 8192)]
        finally:
            await database.close()

    asyncio.run(scenario())


def upload(
    client: TestClient,
    conversation: str,
    name: str,
    data: bytes,
    *,
    synthetic: bool = True,
) -> Response:
    return cast(
        Response,
        client.post(
            "/api/v1/files",
            content=data,
            headers={
                **csrf(client),
                "X-FinFetch-Conversation": conversation,
                "X-FinFetch-Filename": name,
                "X-FinFetch-Synthetic": str(synthetic).lower(),
                "Content-Type": "application/octet-stream",
            },
        ),
    )


def start(
    client: TestClient, conversation: str, files: list[dict[str, object]]
) -> Response:
    return cast(
        Response,
        client.post(
            f"/api/v1/conversations/{conversation}/messages",
            json={"content": "Calculate the synthetic amounts.", "attachments": files},
            headers={**csrf(client), "Idempotency-Key": str(uuid4())},
        ),
    )


@pytest.mark.integration
def test_library_file_promotion_reuse_download_and_invalidation(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = settings.model_copy(
        update={"ai_fixtures": True, "attachment_fixtures": True}
    )
    original = b"Quarter,Amount\nQ1,12.10\nQ2,0.20\n"
    with client_for(config) as owner, client_for(config) as stranger:
        email = address()
        verified_account(owner, email)
        verified_account(stranger, address())
        first = send(owner, "/conversations").json()["id"]
        second = send(owner, "/conversations").json()["id"]
        third = send(owner, "/conversations").json()["id"]
        foreign = send(stranger, "/conversations").json()["id"]
        raw = upload(owner, first, "sample.csv", original)
        assert raw.status_code == 201
        fid = raw.json()["id"]
        selected = {"file_id": fid, "sheet": "CSV", "cell_range": "B2:B3"}
        assert raw.json()["scope"] == "chat" and raw.json()["expires_at"]
        assert owner.get("/api/v1/library").json()["counts"]["file"] == 1
        assert (
            owner.get("/api/v1/library?category=file&file_scope=chat").json()["total"]
            == 1
        )
        assert start(owner, second, [selected]).status_code == 422
        for suffix in ("", "/download", "/impact"):
            assert stranger.get(f"/api/v1/files/{fid}{suffix}").status_code == 404
        assert send(stranger, f"/files/{fid}/save").status_code == 404
        assert send(stranger, f"/files/{fid}/preview", selected).status_code == 404
        assert owner.post(f"/api/v1/files/{fid}/save").status_code == 403
        for _ in range(2):
            promoted = send(owner, f"/files/{fid}/save")
            assert promoted.status_code == 200
            assert (
                promoted.json()["id"] == fid
                and promoted.json()["scope"] == "library"
                and promoted.json()["expires_at"] is None
            )
        assert (
            send(owner, f"/files/{fid}?draft_only=true", method="DELETE").status_code
            == 409
        )
        assert owner.get("/api/v1/files").json()["usage"]["used_bytes"] == len(original)
        assert owner.get("/api/v1/files").json()["usage"]["used_files"] == 1
        assert (
            owner.get("/api/v1/library?category=file&file_scope=library").json()[
                "total"
            ]
            == 1
        )
        assert (
            send(owner, f"/files/{fid}", {"title": "Revenue sample"}, "PATCH").json()[
                "filename"
            ]
            == "sample.csv"
        )
        assert owner.get("/api/v1/library?category=file&q=revenue").json()["total"] == 1
        preview = send(owner, f"/files/{fid}/preview", selected)
        assert preview.status_code == 200 and "12.1" in preview.json()["text"]
        download = owner.get(f"/api/v1/files/{fid}/download")
        assert (
            download.content == original
            and download.headers["content-type"] == "application/octet-stream"
        )
        assert (
            "attachment;" in download.headers["content-disposition"]
            and download.headers["x-content-type-options"] == "nosniff"
        )
        assert "no-store" in download.headers["cache-control"]
        assert start(stranger, foreign, [selected]).status_code == 422
        assert (
            send(owner, f"/conversations/{first}", method="DELETE").status_code == 204
        )
        assert owner.get(f"/api/v1/files/{fid}").status_code == 200
        runs = []
        for chat in (second, third):
            begun = start(owner, chat, [selected])
            assert begun.status_code == 202, begun.text
            rid = begun.json()["id"]
            assert owner.get(f"/api/v1/ai/runs/{rid}/stream").status_code == 200
            assert send(owner, f"/ai/runs/{rid}/save").status_code == 200
            runs.append(rid)
        assert owner.get(f"/api/v1/files/{fid}/impact").json() == {
            "conversations": 2,
            "saved_responses": 2,
        }
        queued = start(owner, third, [selected])
        assert queued.status_code == 202
        queued_id = queued.json()["id"]
        assert send(owner, f"/files/{fid}", method="DELETE").status_code == 204
        assert owner.get(f"/api/v1/ai/runs/{queued_id}").json()["state"] == "cancelled"
        assert owner.get(f"/api/v1/files/{fid}/download").status_code == 404
        assert owner.get("/api/v1/files").json()["usage"]["used_bytes"] == 0
        for rid in runs:
            view = owner.get(f"/api/v1/ai/runs/{rid}").json()
            assert (
                not view["can_save"]
                and not view["can_export"]
                and view["presentation"] is None
            )
            assert "12.3" not in view["content"]
            assert send(owner, f"/ai/runs/{rid}/export").status_code == 403
            assert not owner.get(f"/api/v1/library/response/{rid}").json()["available"]

        # New private synthetic images retain exactly one original object, while
        # previews strip metadata. A legacy sanitized image is labeled separately.
        metadata = PngInfo()
        metadata.add_text("private", "synthetic marker")
        buffer = io.BytesIO()
        Image.new("RGB", (8, 6)).save(buffer, format="PNG", pnginfo=metadata)
        original_image = buffer.getvalue()
        uploaded = owner.post(
            "/api/v1/files",
            content=original_image,
            headers={
                **csrf(owner),
                "X-FinFetch-Scope": "library",
                "X-FinFetch-Filename": "image.png",
                "X-FinFetch-Synthetic": "true",
                "Content-Type": "application/octet-stream",
            },
        )
        assert uploaded.status_code == 201, uploaded.text
        image_id = uploaded.json()["id"]
        assert uploaded.json()["original_available"]
        assert owner.get(f"/api/v1/files/{image_id}/download").content == original_image
        result = send(owner, f"/files/{image_id}/preview", {"file_id": image_id}).json()
        with Image.open(io.BytesIO(base64.b64decode(result["image"]))) as image:
            assert "private" not in image.info
        # Management remains available even if processing is subsequently gated.
        app = cast(FastAPI, owner.app)
        app.state.config = config.model_copy(update={"attachment_fixtures": False})
        try:
            gated = owner.get("/api/v1/files").json()
            assert not gated["enabled"] and gated["items"][0]["state"] == "unavailable"
            assert owner.get(f"/api/v1/files/{image_id}/download").status_code == 503
            assert (
                send(
                    owner, f"/files/{image_id}/preview", {"file_id": image_id}
                ).status_code
                == 503
            )
        finally:
            app.state.config = config
        monkeypatch.setattr(attachments, "ACCOUNT_FILES", 1)
        assert (
            upload(owner, second, "more.txt", b"synthetic content").status_code == 409
        )

        async def verify_cleanup() -> None:
            database = Database(config.database)
            try:
                assert (
                    await attachments.cleanup(
                        config, datetime.now(UTC) + timedelta(days=8)
                    )
                    >= 0
                )
                async with database.sessions.begin() as db:
                    row = await db.get(Attachment, UUID(image_id))
                    assert row is not None and row.expires_at is None
                    account = await db.scalar(
                        select(Account).where(Account.email == email)
                    )
                    assert account is not None
                    await queue_deletion(db, account)
                await purge_accounts(database)
                async with database.sessions.begin() as db:
                    assert await db.get(Attachment, UUID(image_id)) is None
            finally:
                await database.close()

        asyncio.run(verify_cleanup())


@pytest.mark.integration
def test_owned_attachment_lifecycle_and_revocation(settings: Settings) -> None:
    config = settings.model_copy(
        update={"ai_fixtures": True, "attachment_fixtures": True}
    )
    content = b"Quarter,Amount\nQ1,12.10\nQ2,0.20\n"
    with client_for(config) as owner, client_for(config) as stranger:
        verified_account(owner, address())
        verified_account(stranger, address())
        status = owner.get("/api/v1/ai/status").json()
        assert status["attachments"] and not status["live_inference"]
        cid = send(owner, "/conversations").json()["id"]
        other = send(owner, "/conversations").json()["id"]
        foreign = send(stranger, "/conversations").json()["id"]
        assert (
            upload(owner, cid, "private.csv", content, synthetic=False).status_code
            == 422
        )
        assert upload(stranger, cid, "sample.csv", content).status_code == 404
        assert upload(owner, cid, "bad.pdf", content).status_code == 422
        assert upload(owner, cid, "big.txt", b"x" * (MAX_FILE + 1)).status_code == 413
        pdfs = [upload(owner, cid, f"sample{index}.pdf", pdf(11)) for index in range(2)]
        assert all(item.status_code == 201 for item in pdfs)
        refs = [
            {"file_id": item.json()["id"], "page_from": 1, "page_to": 11}
            for item in pdfs
        ]
        assert start(owner, cid, refs).status_code == 422
        for item in pdfs:
            assert (
                send(owner, f"/files/{item.json()['id']}", method="DELETE").status_code
                == 204
            )
        actual = upload(owner, cid, "sample.csv", content)
        assert actual.status_code == 201, actual.text
        fid = actual.json()["id"]
        assert "content" not in actual.json()
        path = f"/api/v1/files/{fid}"
        assert owner.get(path).status_code == 200
        assert stranger.get(path).status_code == 404
        assert send(stranger, f"/files/{fid}", method="DELETE").status_code == 404
        assert owner.delete(path).status_code == 403
        reference = {"file_id": fid, "sheet": "CSV", "cell_range": "B2:B3"}
        assert start(owner, other, [reference]).status_code == 422
        assert start(stranger, foreign, [reference]).status_code == 422
        assert (
            start(owner, cid, [reference | {"cell_range": "B2:B4"}]).status_code == 422
        )
        assert start(owner, cid, [reference, reference]).status_code == 422
        submitted = start(owner, cid, [reference])
        assert submitted.status_code == 202, submitted.text
        retention = owner.get(path).json()["expires_at"]
        before = datetime.fromisoformat(actual.json()["expires_at"])
        after = datetime.fromisoformat(retention)
        assert timedelta(days=5, hours=23) < after - before < timedelta(days=6, hours=1)
        run_id = submitted.json()["id"]
        response = owner.get(f"/api/v1/ai/runs/{run_id}/stream")
        assert response.status_code == 200
        assert "sum 12.30 (2 numeric cells)" in response.text, response.text
        history = owner.get(f"/api/v1/conversations/{cid}").json()["messages"]
        assert history[0]["attachments"][0]["selection"]["cell_range"] == "B2:B3"
        assert "12.30" in history[1]["content"]
        presentation = history[1]["run"]["presentation"]
        assert presentation["rows"][0]["value"] == "12.30"
        assert "B2, B3" in presentation["citations"][0]["details"]
        assert send(owner, f"/ai/runs/{run_id}/save").status_code == 200
        assert send(owner, f"/ai/runs/{run_id}/export").status_code == 200
        assert send(owner, f"/files/{fid}", method="DELETE").status_code == 204
        assert owner.get(path).status_code == 404
        refreshed = owner.get(f"/api/v1/conversations/{cid}").json()["messages"]
        assert refreshed[0]["attachments"][0]["state"] == "unavailable"
        assert "Calculate the synthetic amounts." == refreshed[0]["content"]
        assert "12.30" not in refreshed[1]["content"]
        assert "unavailable" in refreshed[1]["content"]
        assert refreshed[1]["run"]["presentation"] is None
        assert send(owner, f"/ai/runs/{run_id}/export").status_code == 403
        assert "12.30" not in owner.get(f"/api/v1/ai/runs/{run_id}/stream").text
        assert start(owner, cid, [reference]).status_code == 422


@pytest.mark.integration
def test_gate_quota_expiry_and_cascade(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = settings.model_copy(
        update={"ai_fixtures": True, "attachment_fixtures": True}
    )
    monkeypatch.setattr(attachments, "ACCOUNT_BYTES", 30)
    with client_for(config) as owner:
        verified_account(owner, address())
        cid = send(owner, "/conversations").json()["id"]
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(upload, owner, cid, name, b"synthetic text sample")
                for name in ("first.txt", "second.txt")
            ]
            results = [future.result(timeout=15) for future in futures]
        assert sorted(result.status_code for result in results) == [201, 409]
        one = next(result for result in results if result.status_code == 201)
        assert one.status_code == 201, one.text
        fid = one.json()["id"]
        assert (
            upload(owner, cid, "more.txt", b"another synthetic sample").status_code
            == 409
        )
        queued = start(owner, cid, [{"file_id": fid}])
        assert queued.status_code == 202
        run_id = queued.json()["id"]
        assert send(owner, f"/files/{fid}", method="DELETE").status_code == 204
        assert owner.get(f"/api/v1/ai/runs/{run_id}").json()["state"] == "cancelled"
        second = upload(owner, cid, "sample.txt", b"synthetic content")
        assert second.status_code == 201
        expired = UUID(second.json()["id"])

        async def expire() -> None:
            database = Database(settings.database)
            try:
                async with database.sessions.begin() as db:
                    await db.execute(
                        update(Attachment)
                        .where(Attachment.id == expired)
                        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
                    )
                assert await attachments.cleanup(config, datetime.now(UTC)) >= 1
                async with database.sessions.begin() as db:
                    assert await db.get(Attachment, expired) is None
                    row = await db.get(Run, UUID(run_id))
                    assert row is not None and row.tool_result == {"attachment": True}
            finally:
                await database.close()

        asyncio.run(expire())
        third = upload(owner, cid, "third.txt", b"synthetic content")
        assert third.status_code == 201
        assert send(owner, f"/conversations/{cid}", method="DELETE").status_code == 204

        async def gone() -> None:
            database = Database(settings.database)
            try:
                async with database.sessions.begin() as db:
                    assert (
                        await db.scalar(
                            select(Attachment.id).where(
                                Attachment.id == UUID(third.json()["id"])
                            )
                        )
                        is None
                    )
            finally:
                await database.close()

        asyncio.run(gone())
    with client_for(
        config.model_copy(update={"attachment_fixtures": False})
    ) as disabled:
        verified_account(disabled, address())
        cid = send(disabled, "/conversations").json()["id"]
        assert disabled.get("/api/v1/ai/status").json()["attachments"] is False
        assert upload(disabled, cid, "sample.txt", b"synthetic file").status_code == 503


@pytest.mark.integration
def test_delete_during_processing_and_account_purge(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = settings.model_copy(
        update={"ai_fixtures": True, "attachment_fixtures": True}
    )
    entered, release = Event(), Event()

    async def delayed(*_: object) -> str:
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)
        return "Synthetic delayed value 999999"

    monkeypatch.setattr(attachments, "analyze", delayed)
    email = address()
    with client_for(config) as owner:
        verified_account(owner, email)
        cid = send(owner, "/conversations").json()["id"]
        uploaded = upload(owner, cid, "sample.txt", b"synthetic content")
        assert uploaded.status_code == 201
        fid = uploaded.json()["id"]
        queued = start(owner, cid, [{"file_id": fid}])
        assert queued.status_code == 202
        run = queued.json()["id"]
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(owner.get, f"/api/v1/ai/runs/{run}/stream")
            try:
                assert entered.wait(5)
                assert send(owner, f"/files/{fid}", method="DELETE").status_code == 204
            finally:
                release.set()
            response = future.result(timeout=10)
            assert "999999" not in response.text
            assert '"state": "cancelled"' in response.text
        next_file = upload(owner, cid, "purge.txt", b"synthetic account purge")
        assert next_file.status_code == 201
        attachment_id = UUID(next_file.json()["id"])

        async def purge() -> None:
            database = Database(settings.database)
            try:
                async with database.sessions.begin() as db:
                    account = await db.scalar(
                        select(Account).where(Account.email == email)
                    )
                    assert account is not None
                    await queue_deletion(db, account)
                await purge_accounts(database)
                async with database.sessions.begin() as db:
                    assert await db.get(Attachment, attachment_id) is None
            finally:
                await database.close()

        asyncio.run(purge())
