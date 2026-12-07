"""
Unit tests for voice_message_service:
- Patient audio upload validation (size, duration)
- Rate limiting (5 messages/hour/patient)
- Caregiver reply (voice or text for TTS)
- Read / listened status transitions
- Streaming audio checks
"""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.models.user import User
from app.models.voice_message import VoiceMessage, VoiceMessageSenderRole, VoiceMessageStatus
from app.services import voice_message_service


@pytest.fixture
def mock_db():
    db = AsyncMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.refresh = AsyncMock()
    return db


@pytest.mark.asyncio
async def test_patient_rate_limit_enforced_at_five_messages(mock_db):
    patient_id = uuid.uuid4()

    # Mock count = 5
    mock_result = MagicMock()
    mock_result.scalar.return_value = 5
    mock_db.execute.return_value = mock_result

    with pytest.raises(HTTPException) as exc_info:
        await voice_message_service.check_patient_rate_limit(mock_db, patient_id)

    assert exc_info.value.status_code == 429
    assert "Maximum 5 voice messages per hour" in exc_info.value.detail


@pytest.mark.asyncio
async def test_patient_upload_rejects_empty_audio(mock_db):
    patient_id = uuid.uuid4()
    mock_result = MagicMock()
    mock_result.scalar.return_value = 1
    mock_db.execute.return_value = mock_result

    with pytest.raises(HTTPException) as exc_info:
        await voice_message_service.save_patient_voice_message(
            mock_db,
            patient_id=patient_id,
            audio_bytes=b"",
        )
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_patient_upload_rejects_files_exceeding_2mb(mock_db):
    patient_id = uuid.uuid4()
    mock_result = MagicMock()
    mock_result.scalar.return_value = 0
    mock_db.execute.return_value = mock_result

    oversized = b"0" * (2 * 1024 * 1024 + 10)
    with pytest.raises(HTTPException) as exc_info:
        await voice_message_service.save_patient_voice_message(
            mock_db,
            patient_id=patient_id,
            audio_bytes=oversized,
        )
    assert exc_info.value.status_code == 413


@pytest.mark.asyncio
@patch("app.services.alert_service.create_alert")
@patch("app.services.notification_service.notify_caregivers_of_alert")
async def test_patient_upload_persists_and_emits_alert(
    mock_notify, mock_alert, mock_db
):
    patient_id = uuid.uuid4()
    # Rate limit check passes
    mock_count_res = MagicMock()
    mock_count_res.scalar.return_value = 2

    # Patient query
    mock_patient = MagicMock()
    mock_patient.full_name = "Alice Smith"
    mock_pat_res = MagicMock()
    mock_pat_res.scalar_one_or_none.return_value = mock_patient

    mock_db.execute.side_effect = [mock_count_res, mock_pat_res]

    fake_alert = MagicMock()
    mock_alert.return_value = fake_alert

    audio_data = b"RIFFFAKEWAVEDATA"
    msg = await voice_message_service.save_patient_voice_message(
        mock_db,
        patient_id=patient_id,
        audio_bytes=audio_data,
        mime_type="audio/webm",
        duration_seconds=12.4,
    )

    assert mock_db.add.called
    assert msg.patient_id == patient_id
    assert msg.sender_role == VoiceMessageSenderRole.PATIENT
    assert msg.size_bytes == len(audio_data)
    assert msg.status == VoiceMessageStatus.SENT
    assert mock_alert.called
    assert mock_notify.called


@pytest.mark.asyncio
async def test_caregiver_reply_rejects_empty_content(mock_db):
    patient_id = uuid.uuid4()
    caregiver = User(id=uuid.uuid4(), name="Dr. Bob")

    with pytest.raises(HTTPException) as exc_info:
        await voice_message_service.save_caregiver_voice_message(
            mock_db,
            patient_id=patient_id,
            caregiver_user=caregiver,
            audio_bytes=None,
            text_content="",
        )
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_caregiver_text_reply_persists_content(mock_db):
    patient_id = uuid.uuid4()
    caregiver = User(id=uuid.uuid4(), name="Dr. Bob")

    msg = await voice_message_service.save_caregiver_voice_message(
        mock_db,
        patient_id=patient_id,
        caregiver_user=caregiver,
        text_content="Stay where you are, I'm coming to pick you up.",
    )

    assert mock_db.add.called
    assert msg.sender_role == VoiceMessageSenderRole.CAREGIVER
    assert msg.text_content == "Stay where you are, I'm coming to pick you up."
    assert msg.sender_user_id == caregiver.id


@pytest.mark.asyncio
async def test_mark_as_listened_transitions_status(mock_db):
    msg_id = uuid.uuid4()
    msg = VoiceMessage(
        id=msg_id,
        patient_id=uuid.uuid4(),
        status=VoiceMessageStatus.SENT,
        listened_at=None,
    )

    mock_res = MagicMock()
    mock_res.scalar_one_or_none.return_value = msg
    mock_db.execute.return_value = mock_res

    updated = await voice_message_service.mark_message_as_listened(mock_db, msg_id)
    assert updated.status == VoiceMessageStatus.LISTENED
    assert updated.listened_at is not None

