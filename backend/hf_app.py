"""Hugging Face Spaces entrypoint: mounts a minimal Gradio status page on our FastAPI app."""

import os

import gradio as gr
import uvicorn

from app.main import app as fastapi_app

with gr.Blocks(title="Social Studio API") as status_page:
    gr.Markdown(
        "# Social Studio API\n\n"
        "The FastAPI backend is running.\n\n"
        "- Health check: `/health`\n"
        "- Interactive API docs: `/docs`"
    )

# All FastAPI routes (/health, /docs, /api/*) are already registered on fastapi_app,
# so they take priority. Gradio handles "/" so Hugging Face sees the Space as healthy.
app = gr.mount_gradio_app(fastapi_app, status_page, path="/")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "7860"))
    uvicorn.run(app, host="0.0.0.0", port=port)
