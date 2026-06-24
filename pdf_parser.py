from langchain_docling.loader import DoclingLoader
from pathlib import Path

print("hello world")

# file_path = Path(__file__).parent / "pdf_folder"
# print(file_path)

FILE_PATH = "pdf_folder/MIT_v0.1_State_of_AI_in_Business_2025_Report.pdf"

loader = DoclingLoader(file_path=FILE_PATH)

# Load all documents
documents = loader.load()

# For large datasets, lazily load documents
for document in loader.lazy_load():
    print(document)
    break


# from PyPDF2 import PdfReader

# reader = PdfReader(FILE_PATH)

# # Number of pages
# print(len(reader.pages))

# # Read text from all pages
# for page in reader.pages:
#     text = page.extract_text()
#     print(text)