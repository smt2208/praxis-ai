"""Public search tools shared by the orchestrator and the research workflow."""
from langchain_core.tools import BaseTool

from app.agents.tools.academic import arxiv_search_tool, pubmed_search_tool
from app.agents.tools.encyclopedia import wikipedia_search_tool
from app.agents.tools.web_search import web_search_tool

SEARCH_TOOLS: tuple[BaseTool, ...] = (arxiv_search_tool, pubmed_search_tool, wikipedia_search_tool, web_search_tool)
