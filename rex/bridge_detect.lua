-- Run inside the terminal's Rex server. Only Boolean flags leaves this action.
local pending_questions = require("bridge_questions")

local function check(ctx, expected)
  if ctx.server or not ctx.session_id or not ctx.block_id or expected.pid <= 0 or
      (expected.name ~= "claude" and expected.name ~= "codex") then return false end
  local function read(method, args)
    return rex.call("block.method", {session_id=ctx.session_id,block_id=ctx.block_id,method=method,args=args})
  end
  local function same_turn()
    local list = rex.call("session.list_blocks", {session_id=ctx.session_id})
    local placed = false
    for _, b in ipairs(list and list.blocks or {}) do
      if b.block_id == ctx.block_id and b.host_id == expected.host and b.window_id == expected.window and
          b.creator_name == "com.superlogical.terminal" and b.placement == "placed" then placed = true end
    end
    if not placed then return false end
    local p = read("process")
    local fg = p and p.foreground
    if not fg or fg.name ~= expected.name or fg.pid ~= expected.pid then return false end
    local status = read("program_status")
    local found = false
    for _, r in ipairs(status and status.records or {}) do
      if r.owner and r.owner.pid == fg.pid and r.owner.name == fg.name then
        if r.state == "working" or r.state == "blocked" or r.state == "error" then return false end
        if r.state == "done" and r.updated_at == expected.at then found = true end
      end
    end
    return found
  end
  if not same_turn() then return false end
  local data = read("format", {format="text",trim=true,unwrap=true})
  if not data or data.id or type(data.content) ~= "string" then return false end
  local text = data.content:sub(-4096)
  while #text > 0 and text:byte(1) >= 128 and text:byte(1) < 192 do text = text:sub(2) end
  local pending = pending_questions(text) == true
  if same_turn() then return pending, true end
  return false
end

rex.action{
  name = "bridge_detect",
  title = "Check Bridge Turn for Questions",
  args = {host="string",window="string",pid="integer",name="string",at="string"},
  run = function(ctx, expected)
    local pending, checked = check(ctx, expected)
    return {pending=pending == true, checked=checked == true}
  end,
}
