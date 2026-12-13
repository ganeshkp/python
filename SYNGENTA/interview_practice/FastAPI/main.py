from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel, Field

app = FastAPI()

documents = {}
next_id = 1


class Document(BaseModel):
    title: str = Field(min_length=3)
    content: str


def get_current_user():
    return {"user_id": 101}


@app.post("/documents", status_code=201)
async def create_document(doc: Document, user=Depends(get_current_user)):
    global next_id

    doc_id = next_id
    next_id += 1

    documents[doc_id] = {
        **doc.model_dump(),
        "owner_id": user["user_id"],
    }

    return {"id": doc_id}


# retrieve document
@app.get("/documents/{doc_id}")
async def get_document(doc_id: int, user=Depends(get_current_user)):
    doc = documents.get(doc_id)

    if not doc or doc["owner_id"] != user["user_id"]:
        raise HTTPException(404, "Document Not Found")

    return doc


# List documents
@app.get("/documents")
async def list_documents(limit: int = 10, offset: int = 0):
    return list(documents.values())[offset : offset + limit]
