"""Create a sample PDF for testing the RAG pipeline."""

import fitz  # PyMuPDF


def create_sample_pdf(output_path: str = "sample.pdf") -> None:
    doc = fitz.open()

    pages = [
        (
            "Introduction to Retrieval-Augmented Generation",
            "Retrieval-Augmented Generation (RAG) is a technique that combines "
            "the power of large language models with external knowledge retrieval. "
            "Instead of relying solely on the model's training data, RAG systems "
            "first retrieve relevant documents from a knowledge base, then use "
            "those documents as context when generating answers.\n\n"
            "The key advantage of RAG is that it allows AI systems to access "
            "up-to-date information without retraining the model. This makes it "
            "ideal for applications where knowledge changes frequently, such as "
            "customer support, legal research, and medical diagnostics.\n\n"
            "A typical RAG pipeline consists of three main stages: document "
            "ingestion, retrieval, and generation. During ingestion, documents "
            "are split into chunks and converted into vector embeddings. During "
            "retrieval, the user's query is embedded and compared to the document "
            "chunks to find the most relevant matches. Finally, during generation, "
            "the retrieved chunks are provided as context to the language model."
        ),
        (
            "Document Processing and Chunking",
            "Before documents can be used in a RAG system, they must be processed "
            "and split into smaller, manageable chunks. This process is called "
            "chunking and is critical for the system's performance.\n\n"
            "There are several strategies for chunking documents. The simplest "
            "approach is fixed-size chunking, where documents are split into "
            "chunks of a fixed number of characters. A typical chunk size is "
            "500 characters with an overlap of 50 characters between chunks.\n\n"
            "More advanced approaches include semantic chunking, where documents "
            "are split at natural boundaries such as paragraphs or sentences, "
            "and recursive chunking, which tries to maintain the semantic "
            "coherence of each chunk.\n\n"
            "The choice of chunk size affects the system's performance. Smaller "
            "chunks provide more precise retrieval but may lose context. Larger "
            "chunks provide more context but may reduce retrieval accuracy. "
            "A chunk size of 500 characters with 50 characters of overlap is "
            "a good starting point for most applications."
        ),
        (
            "Vector Embeddings and Similarity Search",
            "Vector embeddings are numerical representations of text that capture "
            "its semantic meaning. When text is converted to an embedding, similar "
            "texts are represented by vectors that are close together in the "
            "embedding space.\n\n"
            "The all-MiniLM-L6-v2 model is a popular choice for generating "
            "embeddings. It produces 384-dimensional vectors and is fast enough "
            "to run on CPU while still providing good quality embeddings.\n\n"
            "Once documents are converted to embeddings, they can be stored in a "
            "vector database for efficient similarity search. FAISS (Facebook AI "
            "Similarity Search) is a library for efficient similarity search of "
            "dense vectors. It supports both CPU and GPU execution and can handle "
            "millions of vectors.\n\n"
            "When a user asks a question, the question is converted to an embedding "
            "using the same model, and then FAISS is used to find the most similar "
            "document chunks. The top-k most relevant chunks are then provided as "
            "context to the language model."
        ),
        (
            "Language Models and Generation",
            "Large Language Models (LLMs) are neural networks trained on vast "
            "amounts of text data. They can generate human-like text and answer "
            "questions based on their training data.\n\n"
            "Ollama is a tool that allows you to run LLMs locally on your machine. "
            "It supports various models including Llama, Qwen, and Mistral. For "
            "RAG applications, smaller models like Llama 3.2 3B or Qwen 2.5 3B "
            "are recommended as they are fast enough for real-time interaction "
            "while still providing good quality answers.\n\n"
            "In a RAG system, the language model receives a prompt that includes "
            "the user's question and the retrieved document chunks. The model "
            "then generates an answer based on this context. The prompt typically "
            "includes instructions to only answer based on the provided context "
            "and to cite the sources used.\n\n"
            "Streaming responses are important for user experience. Instead of "
            "waiting for the complete answer, the model sends tokens as they are "
            "generated, allowing the user to see the response being built in "
            "real-time."
        ),
        (
            "System Architecture and Deployment",
            "A production RAG system typically consists of several components: "
            "a frontend interface, a backend API, a vector database, and an LLM "
            "server. These components communicate through well-defined APIs.\n\n"
            "The backend handles document upload, processing, and querying. It "
            "uses Celery for asynchronous task processing, allowing document "
            "ingestion to happen in the background while the user continues to "
            "interact with the system.\n\n"
            "The frontend provides a chat interface where users can ask questions "
            "and see streaming responses. It also includes a document management "
            "section where users can upload and manage their documents.\n\n"
            "Docker is used to containerize the application, making it easy to "
            "deploy and scale. The docker-compose file defines the services and "
            "their dependencies, including PostgreSQL for the database, Redis for "
            "the task queue, and the Ollama server for the LLM."
        ),
    ]

    for title, content in pages:
        page = doc.new_page(width=595, height=842)
        rect = fitz.Rect(72, 72, 523, 770)

        # Title
        title_font = fitz.Font("helv")
        page.insert_text(
            fitz.Point(72, 100),
            title,
            fontsize=16,
            fontname="helv",
            color=(0, 0, 0),
        )

        # Content
        page.insert_textbox(
            rect,
            content,
            fontsize=11,
            fontname="helv",
            color=(0.2, 0.2, 0.2),
        )

    doc.save(output_path)
    doc.close()
    print(f"Created {output_path} with {len(pages)} pages")


if __name__ == "__main__":
    create_sample_pdf()
