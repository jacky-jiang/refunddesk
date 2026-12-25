import json

from mcp import types

from refunddesk.adapters.mcp.schemas import ErrorOut

MESSAGES = {
    'NOT_FOUND': '资源不存在或不可访问',
    'FORBIDDEN': '当前身份无权执行此操作',
    'ORDER_NOT_ELIGIBLE': '订单不符合退款条件',
    'POLICY_UNSUPPORTED': '当前政策不受支持',
    'CONFIRMATION_INVALID': '确认无效，请重新核对并确认',
    'OPERATION_METADATA_REQUIRED': '写操作需要可信确认凭据和幂等键',
    'INVALID_INPUT': '请求参数无效',
    'IDEMPOTENCY_CONFLICT': '同一幂等键不能用于不同操作参数',
    'STATE_CONFLICT': '当前状态不允许此操作，请重新查询',
    'REQUEST_EXPIRED': '申请已过期',
    'SERVICE_UNAVAILABLE': '服务暂不可用，请保留原操作标识',
    'INTERNAL_ERROR': '请求未能完成，请保留原操作标识',
}


def failure(code: str, trace: str) -> types.CallToolResult:
    payload = ErrorOut(code=code, message=MESSAGES.get(code, '操作未完成'),
        retryable=code == 'SERVICE_UNAVAILABLE', trace_id=trace).model_dump(mode='json')
    return types.CallToolResult(is_error=True, structured_content=payload,
        content=[types.TextContent(type='text', text=json.dumps(payload, ensure_ascii=False))])
