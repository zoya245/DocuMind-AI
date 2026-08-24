"""
Test script for the full RAG pipeline.
Tests: login, upload, ingestion, conversation, query, SSE streaming.

Usage:
    python test_pipeline.py
"""

import json
import time

import requests

BASE_URL = "http://localhost:8000/api"
SAMPLE_PDF = "C:/Users/MED/Downloads/RAG_demo/pfe_mohamed_belassal.pdf"
INGESTION_TIMEOUT = 1800  # 30 min for large PDFs


def login():
    print("=== 1. LOGIN ===")
    r = requests.post(
        f"{BASE_URL}/auth/login/",
        json={"username": "admin", "password": "admin1234"},
    )
    r.raise_for_status()
    data = r.json()
    headers = {"Authorization": f"Bearer {data['access']}"}
    refresh_token = data["refresh"]
    print(f"OK — user: {data['user']['username']}")
    return headers, refresh_token


def do_refresh_token(refresh_tok):
    r = requests.post(
        f"{BASE_URL}/auth/refresh/",
        json={"refresh": refresh_tok},
    )
    if r.status_code == 200:
        new_access = r.json()["access"]
        return {"Authorization": f"Bearer {new_access}"}, refresh_tok
    return None, None


def authed_get(headers, refresh_tok, url, **kwargs):
    r = requests.get(url, headers=headers, **kwargs)
    if r.status_code == 401 and refresh_tok:
        new_headers, new_refresh = do_refresh_token(refresh_tok)
        if new_headers:
            headers.update(new_headers)
            refresh_tok = new_refresh
            r = requests.get(url, headers=headers, **kwargs)
    return r, headers, refresh_tok


def cleanup_old_documents(headers, refresh_tok):
    print("\n=== CLEANUP: Remove old documents ===")
    r, headers, refresh_tok = authed_get(headers, refresh_tok, f"{BASE_URL}/documents/")
    docs = r.json().get("results", [])
    for doc in docs:
        requests.delete(f"{BASE_URL}/documents/{doc['id']}/", headers=headers)
        print(f"  Deleted document {doc['id']}: {doc['title']}")
    if not docs:
        print("  No old documents found")
    return headers, refresh_tok


def upload_document(headers):
    print("\n=== 2. UPLOAD DOCUMENT ===")
    with open(SAMPLE_PDF, "rb") as f:
        r = requests.post(
            f"{BASE_URL}/documents/",
            headers=headers,
            files={"file": ("sample.pdf", f, "application/pdf")},
        )
    r.raise_for_status()
    doc = r.json()
    print(f"Uploaded: {doc['title']} | ID: {doc['id']} | Status: {doc['status']}")
    return doc


def wait_for_ingestion(headers, refresh_tok, doc_id, timeout=INGESTION_TIMEOUT):
    print("\n=== 3. WAIT FOR INGESTION ===")
    start = time.time()
    while time.time() - start < timeout:
        r, headers, refresh_tok = authed_get(headers, refresh_tok, f"{BASE_URL}/documents/")
        if r.status_code != 200:
            print(f"\n  HTTP {r.status_code} — retrying...")
            time.sleep(5)
            continue
        doc = next((d for d in r.json().get("results", []) if d["id"] == doc_id), None)
        if not doc:
            print(f"\n  Document {doc_id} not found in response")
            time.sleep(2)
            continue
        status = doc["status"]
        chunks = doc["chunk_count"]
        elapsed = round(time.time() - start, 1)
        print(f"  [{elapsed}s] status={status} chunks={chunks}", end="\r")
        if status == "ready":
            print(f"\n  INGESTION COMPLETE — {chunks} chunks in {elapsed}s")
            return doc, headers, refresh_tok
        if status == "error":
            err = doc.get("error_message", "")
            print(f"\n  INGESTION FAILED{f': {err}' if err else ''}")
            return doc, headers, refresh_tok
        time.sleep(2)
    print(f"\n  TIMEOUT after {timeout}s")
    return None, headers, refresh_tok


def create_conversation(headers):
    print("\n=== 4. CREATE CONVERSATION ===")
    r = requests.post(
        f"{BASE_URL}/conversations/",
        headers=headers,
        json={"title": "Test RAG Pipeline"},
    )
    r.raise_for_status()
    conv = r.json()
    print(f"Conversation ID: {conv['id']} | Title: {conv['title']}")
    return conv


def query_rag(headers, refresh_tok, conv_id, question):
    print(f"\n=== 5. QUERY ===")
    print(f"Question: {question}")
    print("\n--- Streaming Answer ---")

    r = requests.post(
        f"{BASE_URL}/conversations/{conv_id}/query/",
        headers=headers,
        json={"question": question},
        stream=True,
        timeout=300,
    )

    if r.status_code != 200:
        print(f"\nHTTP ERROR {r.status_code}: {r.text}")
        return

    event_type = ""
    full_answer = []
    sources = []

    for line in r.iter_lines(decode_unicode=True):
        if not line:
            continue
        if line.startswith("event:"):
            event_type = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data = json.loads(line.split(":", 1)[1].strip())
            if event_type == "token":
                print(data["text"], end="", flush=True)
                full_answer.append(data["text"])
            elif event_type == "done":
                sources = data.get("sources", [])
            elif event_type == "error":
                print(f"\nERROR: {data['error']}")
                return

    print("\n\n--- Sources ---")
    if sources:
        for i, s in enumerate(sources, 1):
            print(f"  [Source {i}] {s['document']} (score: {s['score']})")
            excerpt = s["excerpt"][:150] + "..."
            print(f"    {excerpt}")
    else:
        print("  No sources returned")

    return "".join(full_answer), sources


def check_message_history(headers, refresh_tok, conv_id):
    print("\n=== 6. MESSAGE HISTORY ===")
    r, headers, refresh_tok = authed_get(
        headers, refresh_tok,
        f"{BASE_URL}/conversations/{conv_id}/messages/",
    )
    r.raise_for_status()
    msgs = r.json()["results"]
    print(f"Total messages: {len(msgs)}")
    for m in msgs:
        content = m["content"]
        preview = content[:100] + "..." if len(content) > 100 else content
        print(f"  [{m['role']}] {preview}")
        if m["sources"]:
            print(f"    Sources: {len(m['sources'])} cited")
    return headers, refresh_tok


def main():
    print("=" * 60)
    print("  RAG PIPELINE TEST")
    print("=" * 60)

    # Step 1: Login
    headers, refresh_tok = login()

    # Cleanup old data
    # headers, refresh_tok = cleanup_old_documents(headers, refresh_tok)

    # Step 2: Upload
    # doc = upload_document(headers)

    # Step 3: Wait for ingestion
    # doc, headers, refresh_tok = wait_for_ingestion(headers, refresh_tok, doc["id"])
    # if not doc or doc["status"] != "ready":
    #     print("\nAborting — document not ready")
    #     return

    # Step 4: Create conversation
    conv = create_conversation(headers)

    # Step 5: Query
    answer, sources = query_rag(
        headers,
        refresh_tok,
        conv["id"],
        "C'est quoi Mamba ? et donne moi les resultats de la recherche sur Mamba",
    )

    # Step 6: Verify history
    check_message_history(headers, refresh_tok, conv["id"])

    print("\n" + "=" * 60)
    print("  TEST COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    main()
