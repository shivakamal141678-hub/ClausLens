import pymupdf

doc = pymupdf.open("resume.pdf")
page = doc[0]
print(page.search_for("2 years"))