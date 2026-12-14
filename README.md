# Gist

Gist was first built at [ACM DiamondHacks](https://github.com/ShamitaGoyal/gist-diamondhacks). This repository is the version I continued after the hackathon.

Gist turns dense research into something you can explore: highlight text, see structure, and ask questions—backed by a model that never runs in the browser with your API keys.

This repository contains the Gist Lens web client in `frontend/` and a FastAPI backend in `backend/` that holds all Gemini calls.

Research today is powerful but heavy. Whether it is a neuroscience paper, a legal opinion, or an engineering report, understanding even a short passage often takes time and background you may not have. We started from a simple frustration: in an age of AI, why does making sense of a paper still feel slow and manual?

We wanted a tool that makes research feel interactive, visual, and intuitive—something that helps you feel inside the document and grasp meaning quickly, instead of rereading the same paragraph for the tenth time.

Since DiamondHacks, Gist reads a PDF into searchable passages, answers from those passages, and can draw the paper as a concept graph.

## Tech stack

**Web client**

- Next.js, React, and TypeScript
- Tailwind CSS
- pdf.js for the reader
- React Flow and dagre for the architecture graph

**API**

- FastAPI
- PyMuPDF for PDF text
- Semantic chunking, with embeddings from Ollama `nomic-embed-text`
- Chroma for the vector store
- BM25 keyword search, combined with semantic search
- Answer generation with Gemini, or with a local Ollama model when Gemini is not selected

Embeddings stay on the local Ollama model. The browser never sees the Gemini key.

## Features

- Upload PDFs and keep them in a library, with an editable name and the date added
- Group chats in the sidebar; groups stay in the browser
- Read the PDF, highlight a passage, and jump back to a cited page
- Chat with the open paper. Answers use retrieved passages and list page citations
- Starter questions when a chat is empty
- Explain mode for a highlighted passage, in plain language
- Explore visually: a recommendation of a concept map, data chart, timeline, or process flow for that passage
- Architecture view: a concept graph of the paper, with notes and links back to the source pages

## Still being made

Explore visually recommends a concept map, data chart, timeline, or process flow. Those four views are not drawn yet. Architecture view is the graph that is available now.
