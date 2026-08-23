from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional
import uuid
from langchain_core.messages import HumanMessage
from app.agent.workflow import build_workflow
from app.memory.need_summary import process_and_save_needs
from app.services.confidence_service import calculate_confidence
from app.platform.rate_limit import enforce_chat_rate_limit
import json

router = APIRouter()
workflow = build_workflow()

class ChatRequest(BaseModel):
    query: str
    session_id: Optional[str] = None

async def stream_agent_response(query: str, session_id: str):
    """流式处理 LangGraph Agent 响应"""
    state = {"messages": [HumanMessage(content=query)]}
    
    route = "unknown"
    source_type = "unknown"
    evidence = ""
    used_tools = []
    evidence_items = []
    full_answer = ""
    
    # 异步执行 workflow，流式获取节点更新
    async for event in workflow.astream_events(state, version="v2"):
        kind = event["event"]
        
        # 捕获状态更新事件，获取路由和来源等信息
        if kind == "on_chain_end" and event["name"] in ["router", "mysql_query", "official_doc_rag", "student_review_rag", "student_review_disabled", "hybrid_sql_rag", "notice_rag"]:
            outputs = event["data"].get("output", {})
            if "route" in outputs:
                route = outputs["route"]
            if "source_type" in outputs:
                source_type = outputs["source_type"]
            if "evidence" in outputs:
                evidence = outputs["evidence"]
            if "used_tools" in outputs:
                used_tools = outputs["used_tools"]
            if "evidence_items" in outputs:
                evidence_items = outputs["evidence_items"]
                
            # 发送状态提示
            status_msg = ""
            if event["name"] == "router":
                status_msg = "正在识别问题类型..."
            elif event["name"] == "mysql_query":
                status_msg = "正在查询课程结构化数据库..."
            elif event["name"] == "official_doc_rag":
                status_msg = "正在检索官方文档..."
            elif event["name"] == "student_review_rag":
                status_msg = "正在检索学生评价..."
            elif event["name"] == "student_review_disabled":
                status_msg = "学生经验功能暂未开放..."
            elif event["name"] == "hybrid_sql_rag":
                status_msg = "正在查询课程库并检索学生评价..."
            elif event["name"] == "notice_rag":
                status_msg = "正在检索最新公告..."
                
            if status_msg:
                yield f"data: {json.dumps({'type': 'status', 'content': status_msg}, ensure_ascii=False)}\n\n"

        # Deterministic refusals bypass the chat model, so LangGraph emits a
        # node result instead of token stream events. Forward that result using
        # the same answer event contract as streamed model output.
        if kind == "on_chain_end" and event["name"] == "generate" and not full_answer:
            outputs = event["data"].get("output", {})
            messages = outputs.get("messages", [])
            if messages:
                deterministic_content = getattr(messages[-1], "content", "")
                if deterministic_content:
                    full_answer = deterministic_content
                    confidence = calculate_confidence(evidence_items)
                    yield f"data: {json.dumps({
                        'type': 'answer',
                        'content': deterministic_content,
                        'route': route,
                        'source_type': source_type,
                        'evidence': evidence,
                        'used_tools': used_tools,
                        'confidence': confidence.model_dump(),
                    }, ensure_ascii=False)}\n\n"
        
        # 捕获 LLM 节点的生成事件
        if kind == "on_chat_model_stream":
            chunk = event["data"]["chunk"]
            
            content = chunk.content
            if content:
                full_answer += content
                confidence = calculate_confidence(evidence_items)
                response_data = {
                    "type": "answer",
                    "content": content,
                    "route": route,
                    "source_type": source_type,
                    "evidence": evidence,
                    "used_tools": used_tools,
                    "confidence": confidence.model_dump(),
                }
                yield f"data: {json.dumps(response_data, ensure_ascii=False)}\n\n"
    
    # 在对话流结束时，调用记录和沉淀逻辑 (同步执行)
    need_summary_saved = process_and_save_needs(
        session_id=session_id,
        user_query=query,
        answer=full_answer,
        route=route,
        source_type=source_type,
        used_tools=used_tools,
        evidence_summary=evidence[:500] if evidence else ""
    )
    
    # 返回最后的标识
    final_confidence = calculate_confidence(evidence_items)
    meta_data = {
        "type": "meta",
        "need_summary_saved": need_summary_saved,
        "confidence": final_confidence.model_dump(),
        "evidence_items": [item.model_dump(mode="json") for item in evidence_items],
    }
    yield f"data: {json.dumps(meta_data, ensure_ascii=False)}\n\n"

@router.post("/chat")
async def chat_endpoint(
    request: ChatRequest,
    _: None = Depends(enforce_chat_rate_limit),
):
    session_id = request.session_id or str(uuid.uuid4())
    return StreamingResponse(
        stream_agent_response(request.query, session_id),
        media_type="text/event-stream"
    )
