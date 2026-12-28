import asyncio

from app.core.config import Settings
from app.ingestion.entities import extract_entities_step
from app.ingestion.file_types import (
    FileRejected,
    require_matching_content,
    sha256_of_file,
)
from app.ingestion.indexing import (
    clear_document_index,
    profile_document_step,
    route_document,
    store_chunks,
    store_tables,
)
from app.ingestion.ocr import OcrOptions
from app.ingestion.parsed import ParseError, ParseRequest, ParseSummary
from app.ingestion.parsing import parse_file_to_disk
from app.ingestion.pipeline import IngestionContext, Pipeline, PipelineStep, StepError
from app.ingestion.pool import ParserCrashed


def check_stored_file(context: IngestionContext) -> None:
    path = context.original_path
    if not path.is_file():
        raise StepError("The uploaded file is missing from disk")
    if path.stat().st_size != context.size_bytes:
        raise StepError("The stored file size does not match the upload")
    if sha256_of_file(path) != context.content_hash:
        raise StepError("The stored file content does not match the upload hash")
    try:
        require_matching_content(path, context.extension)
    except FileRejected as rejection:
        raise StepError(rejection.message) from rejection


async def validate_file(context: IngestionContext) -> IngestionContext:
    await asyncio.to_thread(check_stored_file, context)
    return context


def parse_request_for(context: IngestionContext) -> ParseRequest:
    return ParseRequest(
        source_path=str(context.original_path),
        output_dir=str(context.document_dir),
        extension=context.extension,
        parser_backend=context.settings.parser_backend,
        ocr=OcrOptions(
            enabled=context.settings.ocr_enabled,
            min_confidence=context.settings.ocr_min_confidence,
            max_images=context.settings.ocr_max_images,
            min_image_side=context.settings.ocr_min_image_side,
        ),
    )


async def parse_document(context: IngestionContext) -> IngestionContext:
    try:
        summary = await context.pool.run(parse_file_to_disk, parse_request_for(context))
    except (ParseError, ParserCrashed) as error:
        raise StepError(str(error)) from error
    context.parsed = ParseSummary.model_validate(summary)
    context.step_detail = {
        "parser": context.parsed.parser,
        "pages": context.parsed.page_count,
        "blocks": context.parsed.block_count,
        "tables": context.parsed.table_count,
        "characters": context.parsed.character_count,
        **({"warnings": context.parsed.warnings} if context.parsed.warnings else {}),
    }
    return context


DEFAULT_PIPELINE: Pipeline = (
    PipelineStep("validate_file", validate_file),
    PipelineStep("parse_document", parse_document),
    PipelineStep("profile_document", profile_document_step),
    PipelineStep("route_document", route_document),
    PipelineStep("clear_document_index", clear_document_index),
    PipelineStep("store_tables", store_tables),
    PipelineStep("store_chunks", store_chunks),
)

ENTITY_STEP = PipelineStep("extract_entities", extract_entities_step)


def pipeline_for(settings: Settings) -> Pipeline:
    return (*DEFAULT_PIPELINE, ENTITY_STEP) if settings.graph_enabled else DEFAULT_PIPELINE
