"""Lifecycle for original files and rendered images from /document/split only."""
from datetime import timedelta
from uuid import uuid4

from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from common.exception.app_exception import AppUnauthorizedFailed
from knowledge.models import Document, File, FileSourceType, Knowledge, Paragraph, PublicFileAccess


MARKER = 'kline_split_preview_v1'
PREVIEW_TTL = timedelta(hours=24)


class PreviewPair(serializers.Serializer):
    source_file_id = serializers.UUIDField()
    preview_id = serializers.UUIDField()


class DiscardRequest(serializers.Serializer):
    previews = PreviewPair(many=True, allow_empty=False, max_length=100)


def _owner(context):
    return {key: str(context[key]) for key in ('workspace_id', 'knowledge_id', 'user_id')}


@transaction.atomic
def save_preview(upload, content, images, context):
    """Only newly inserted image rows belong to this preview. Never adopt existing assets."""
    scope = _owner(context)
    knowledge_id = scope['knowledge_id']
    source = File(file_name=upload.name, file_size=upload.size, source_id=knowledge_id,
                  source_type=FileSourceType.KNOWLEDGE)
    source.save(content)
    pair = {'source_file_id': str(source.id), 'preview_id': str(uuid4())}
    rendered = {}
    pending = {str(image.id): image for image in images}
    existing = {str(pk) for pk in File.objects.filter(pk__in=pending.keys()).values_list('pk', flat=True)}
    for key, image in pending.items():
        if key in existing:
            continue
        data = image.meta.pop('content')
        image.meta['knowledge_id'] = knowledge_id
        image.source_type = FileSourceType.KNOWLEDGE
        image.source_id = knowledge_id
        image.save(data)
        rendered[key] = image.sha256_hash
    # The signed inventory is immutable and cannot be confused with arbitrary file metadata.
    inventory = {**scope, **pair, 'sha256': source.sha256_hash, 'images': rendered}
    File.objects.filter(pk=source.pk).update(meta={
        **source.meta, MARKER: signing.dumps(inventory, salt=MARKER, compress=True),
    })
    return pair


def _inventory(source):
    token = (source.meta or {}).get(MARKER)
    if not isinstance(token, str):
        return None
    try:
        data = signing.loads(token, salt=MARKER)
    except (signing.BadSignature, ValueError, TypeError):
        return None
    if (not isinstance(data, dict) or data.get('source_file_id') != str(source.pk)
            or data.get('knowledge_id') != str(source.source_id)
            or source.source_type != FileSourceType.KNOWLEDGE
            or data.get('sha256') != source.sha256_hash):
        return None
    return data


def claim_previews(documents, context):
    """Called inside the document transaction: rollback restores retryable previews."""
    ids = {str(item['source_file_id']) for item in documents if item.get('source_file_id')}
    if not ids:
        return
    sources = File.objects.select_for_update().filter(pk__in=ids).order_by('pk')
    for source in sources:
        ids.discard(str(source.pk))
        if MARKER not in (source.meta or {}):
            continue  # Legacy files retain the existing authorization and linkage path.
        inventory = _inventory(source)
        if not inventory or any(inventory.get(key) != value for key, value in _owner(context).items()):
            raise AppUnauthorizedFailed(403, 'No permission to access')
        meta = source.meta.copy()
        meta.pop(MARKER)
        File.objects.filter(pk=source.pk).update(meta=meta)
    if ids:
        raise AppUnauthorizedFailed(403, 'No permission to access')


def _remove_locked(source, inventory):
    """Only delete a complete, unmodified, unreferenced inventory while holding its source lock."""
    hashes = inventory['images']
    ids = [str(source.pk), *hashes]
    if (Document.objects.filter(meta__source_file_id__in=ids).exists()
            or PublicFileAccess.objects.filter(source_type='FILE', source_id__in=ids).exists()):
        return False
    images = list(File.objects.select_for_update().filter(
        pk__in=hashes.keys(), source_type=FileSourceType.KNOWLEDGE, source_id=source.source_id,
    ).order_by('pk'))
    if {str(image.pk): image.sha256_hash for image in images} != hashes:
        return False
    # Signed ids are generated UUIDs. A saved paragraph may reuse an image independently.
    if images and Paragraph.objects.filter(knowledge_id=source.source_id,
                                           content__iregex='|'.join(hashes)).exists():
        return False
    # Delete individually: File.pre_delete checks all remaining references to each shared loid.
    for image in images:
        image.delete()
    source.delete()
    return True


@transaction.atomic
def discard_previews(workspace_id, knowledge_id, user_id, previews):
    scope = _owner(dict(workspace_id=workspace_id, knowledge_id=knowledge_id, user_id=user_id))
    if not Knowledge.objects.filter(pk=knowledge_id, workspace_id=workspace_id).exists():
        return 0
    pairs = {(str(item['source_file_id']), str(item['preview_id'])) for item in previews}
    sources = File.objects.select_for_update().filter(
        pk__in=[pair[0] for pair in pairs], source_id=str(knowledge_id),
        source_type=FileSourceType.KNOWLEDGE, meta__has_key=MARKER,
    ).order_by('pk')
    removed = 0
    for source in sources:
        data = _inventory(source)
        if (data and (str(source.pk), data['preview_id']) in pairs
                and all(data.get(key) == value for key, value in scope.items())):
            removed += int(_remove_locked(source, data))
    return removed


def expire_previews():
    """Bound each scheduler run, skip active imports and never infer ownership from age."""
    pending = File.objects.filter(source_type=FileSourceType.KNOWLEDGE, meta__has_key=MARKER,
                                  create_time__lt=timezone.now() - PREVIEW_TTL)
    # Rotate half-hour batches so obsolete signatures or referenced rows cannot block later ones.
    batches = max(1, (pending.count() + 24) // 25)
    start = (int(timezone.now().timestamp()) // 1800 % batches) * 25
    candidates = list(pending.order_by('create_time', 'pk').values_list('pk', flat=True)[start:start + 25])
    removed = 0
    for pk in candidates:
        with transaction.atomic():
            source = pending.select_for_update(skip_locked=True).filter(pk=pk).first()
            data = _inventory(source) if source else None
            if (data and data.get('user_id') and data.get('preview_id')
                    and Knowledge.objects.filter(pk=source.source_id, workspace_id=data['workspace_id']).exists()):
                removed += int(_remove_locked(source, data))
    return removed
