import re
from src.utils.logger import getLogger
from typing import Dict, List, Optional

from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import (
    PdfPipelineOptions,
    TableFormerMode,
)
from docling_core.types.doc import TableItem, PictureItem, TextItem
from docling_core.types.doc.labels import DocItemLabel
from langchain_core.documents import Document

logger = getLogger(__name__)

TEXT_LABELS = {
    DocItemLabel.TEXT,
    DocItemLabel.PARAGRAPH,
    DocItemLabel.TITLE,
    DocItemLabel.SECTION_HEADER,
    DocItemLabel.CAPTION,
    DocItemLabel.LIST_ITEM,
}

URL_REGEX = re.compile(r"https?://[^\s\)\]\>,\"']+")


class DoclingPDFExtractor:

    def __init__(
        self,
        do_ocr: bool = True,
        force_full_page_ocr: bool = False,
        table_mode: TableFormerMode = TableFormerMode.ACCURATE,
        images_scale: float = 2.0,
        image_text_overlap_threshold: float = 0.5,
    ):
        self.image_text_overlap_threshold = image_text_overlap_threshold

        logger.info("Initializing Docling pipeline options")
        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = do_ocr
        pipeline_options.ocr_options.force_full_page_ocr = force_full_page_ocr

        pipeline_options.do_table_structure = True
        pipeline_options.table_structure_options.mode = table_mode
        pipeline_options.table_structure_options.do_cell_matching = True

        # generate_picture_images gives us the picture's bbox/crop so we can
        # later match OCR'd TextItems that visually overlap it. No VLM/
        # captioning model is used — image "text" comes entirely from the
        # OCR engine below (do_ocr=True), same as scanned-page text.
        pipeline_options.generate_picture_images = True
        pipeline_options.images_scale = images_scale

        logger.info("Building DocumentConverter (models load/cache here)")
        self.converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
            }
        )
        logger.info("DoclingPDFExtractor ready")

    # ---------------- internal helpers ----------------

    @staticmethod
    def _bbox_overlap_ratio(text_bbox, pic_bbox) -> float:
        left = max(text_bbox.l, pic_bbox.l)
        right = min(text_bbox.r, pic_bbox.r)
        top = max(min(text_bbox.t, text_bbox.b), min(pic_bbox.t, pic_bbox.b))
        bottom = min(max(text_bbox.t, text_bbox.b), max(pic_bbox.t, pic_bbox.b))

        if right <= left or bottom <= top:
            return 0.0

        intersection = (right - left) * (bottom - top)
        text_area = abs(text_bbox.r - text_bbox.l) * abs(text_bbox.t - text_bbox.b)
        return intersection / text_area if text_area > 0 else 0.0

    def _map_picture_text(self, doc) -> Dict[int, str]:
        """Associate OCR'd TextItems with the picture they visually sit inside."""
        picture_text_by_id: Dict[int, str] = {}
        for picture in doc.pictures:
            if not picture.prov:
                continue
            pic_page = picture.prov[0].page_no
            pic_bbox = picture.prov[0].bbox

            matched = []
            for text_item in doc.texts:
                if not text_item.prov:
                    continue
                t_prov = text_item.prov[0]
                if t_prov.page_no != pic_page:
                    continue
                if (
                    self._bbox_overlap_ratio(t_prov.bbox, pic_bbox)
                    > self.image_text_overlap_threshold
                ):
                    matched.append(text_item.text)

            if matched:
                picture_text_by_id[id(picture)] = "\n".join(matched)

        logger.debug(f"Mapped overlapping OCR text for {len(picture_text_by_id)} picture(s)")
        return picture_text_by_id

    @staticmethod
    def _extract_links_from_text(text: str) -> List[str]:
        links = set()
        for match in URL_REGEX.findall(text or ""):
            links.add(match.rstrip(".,;:"))
        return sorted(links)

    @staticmethod
    def _item_hyperlinks(item) -> List[str]:
        links = set()
        hyperlink = getattr(item, "hyperlink", None)
        if hyperlink:
            links.add(str(hyperlink))
        return sorted(links)

    def _table_to_markdown(self, table: TableItem, doc) -> str:
        """Export a table's full content, whole, regardless of size."""
        try:
            return table.export_to_markdown(doc=doc)
        except Exception:
            logger.exception("export_to_markdown failed; falling back to dataframe")
        try:
            return table.export_to_dataframe().to_markdown(index=False)
        except Exception:
            logger.exception("Both table export paths failed; returning raw cell text")
            cells = getattr(table.data, "table_cells", []) if table.data else []
            return "\n".join(getattr(c, "text", "") for c in cells)

    @staticmethod
    def _page_no(item) -> Optional[int]:
        prov = getattr(item, "prov", None)
        if prov:
            return prov[0].page_no
        return None

    # ---------------- per-item builders ----------------

    def _build_text_document(self, item: TextItem, source: str) -> Optional[Document]:
        text = (item.text or "").strip()
        if not text:
            return None

        links = set(self._item_hyperlinks(item))
        links.update(self._extract_links_from_text(text))

        return Document(
            page_content=text,
            metadata={
                "source": source,
                "content_type": "text",
                "label": str(item.label),
                "page": self._page_no(item),
                "links": sorted(links),
            },
        )

    def _build_table_document(self, item: TableItem, doc, source: str) -> Optional[Document]:
        table_markdown = self._table_to_markdown(item, doc)
        if not table_markdown or not table_markdown.strip():
            logger.debug(f"Skipping empty table on page {self._page_no(item)}")
            return None

        return Document(
            page_content=table_markdown,
            metadata={
                "source": source,
                "content_type": "table",
                "page": self._page_no(item),
                "links": self._extract_links_from_text(table_markdown),
            },
        )

    def _build_picture_document(
        self, item: PictureItem, source: str, picture_text_by_id: Dict[int, str]
    ) -> Document:
        page_content = picture_text_by_id.get(id(item), "")
        if not page_content:
            logger.debug(
                f"Picture on page {self._page_no(item)} has no overlapping OCR "
                "text; emitting with empty page_content."
            )

        links = set(self._item_hyperlinks(item))
        links.update(self._extract_links_from_text(page_content))

        return Document(
            page_content=page_content,
            metadata={
                "source": source,
                "content_type": "image",
                "page": self._page_no(item),
                "has_ocr_overlap_text": bool(page_content),
                "links": sorted(links),
            },
        )

    # ---------------- process pdf starting ----------------

    def process(self, source: str) -> List[Document]:
        logger.info(f"Converting document: {source}")
        try:
            result = self.converter.convert(source)
        except Exception:
            logger.exception(f"Docling conversion failed for source: {source}")
            raise

        doc = result.document
        picture_text_by_id = self._map_picture_text(doc)

        documents: List[Document] = []
        counts = {"text": 0, "table": 0, "image": 0, "other": 0}

        logger.info("Walking document items in reading order (no chunking)")
        for item, _level in doc.iterate_items():
            doc_obj: Optional[Document] = None

            if isinstance(item, TableItem):
                doc_obj = self._build_table_document(item, doc, source)
                content_type = "table"
            elif isinstance(item, PictureItem):
                doc_obj = self._build_picture_document(item, source, picture_text_by_id)
                content_type = "image"
            elif isinstance(item, TextItem):
                doc_obj = self._build_text_document(item, source)
                content_type = "text"
            else:
                content_type = "other"
                logger.debug(f"Skipping unrecognized item type: {type(item)}")

            if doc_obj is None:
                continue

            counts[content_type] = counts.get(content_type, 0) + 1
            documents.append(doc_obj)

        for doc_id, doc_obj in enumerate(documents, start=1):
            doc_obj.metadata["doc_id"] = doc_id

        logger.info(
            f"Extraction complete for {source}: "
            f"{len(documents)} items "
            f"(text={counts['text']}, table={counts['table']}, image={counts['image']})"
        )
        return documents

if __name__ == "__main__":
    sources = [
        r"C:\Users\SQGG7074\Documents\Projects\Discoble\ccm-ai-ingestion-pipeline\Confluence Data Storage and CDC for Vector Database Synchronization.pdf"
    ]
    extractor = DoclingPDFExtractor()
    all_documents: List[Document] = []
    for source in sources:
        all_documents.extend(extractor.process(source))

    logger.info(f"{len(all_documents)} total chunks extracted across {len(sources)} source(s)")
    for d in all_documents:
        print("=" * 80)
        print(f"[{d.metadata['content_type']}] (page {d.metadata['page']}) links={d.metadata['links']}")
        print(d.page_content)

    print(all_documents)
