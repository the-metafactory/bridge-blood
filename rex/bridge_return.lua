-- Loaded on the Rex server. Routes live only for this configuration lifetime.
local routes = {}
local function valid(id, prefix)
  if type(id) ~= "string" or id:sub(1,#prefix) ~= prefix then return false end
  local a,b,c,d,e = id:sub(#prefix+1):match("^(%x+)%-(%x+)%-(%x+)%-(%x+)%-(%x+)$")
  return a and #a == 8 and #b == 4 and #c == 4 and #d == 4 and #e == 12
end

-- Inspect only the exact placed terminal. No titles, transcripts or worker input.
local function bridge(session, block)
  if not valid(session, "session:") or not valid(block, "block:") then return nil end
  local list = rex.call("session.list_blocks", {session_id=session})
  for _, b in ipairs(list and list.blocks or {}) do
    if b.block_id == block and b.creator_name == "com.superlogical.terminal"
        and b.placement == "placed" and valid(b.window_id, "window:") then
      local process = rex.call("block.method", {session_id=session, block_id=block, method="process"})
      local fg = process and process.foreground
      if fg and fg.name == "bridge_blood" and type(fg.pid) == "number" and fg.pid > 0 then
        return {session_id=session, window_id=b.window_id, block_id=block, pid=fg.pid}
      end
    end
  end
end

local function remember(client, route)
  -- Retire old connections without mapping a device label to a new connection.
  local list = rex.call("client.list", {})
  if not list then return false end
  local connected = {}
  for _, c in ipairs(list.clients or {}) do
    if c.connection_state == "connected" then connected[c.client_id] = true end
  end
  if not connected[client] then return false end
  local attached = rex.call("client.list", {session_id=route.session_id})
  local found = false
  for _, c in ipairs(attached and attached.clients or {}) do
    if c.client_id == client then found = true end
  end
  if not found then return false end
  for id in pairs(routes) do if not connected[id] then routes[id] = nil end end
  routes[client] = route
  return true
end

rex.action{
  name = "bridge_remember",
  title = "Remember Bridge Window",
  args = {client_id="string", session_id="string", window_id="string", block_id="string"},
  run = function(ctx, args)
    if ctx.server or ctx.session_id ~= args.session_id or ctx.block_id ~= args.block_id
        or not valid(args.client_id, "client:") then return {ok=false} end
    local route = bridge(args.session_id, args.block_id)
    if not route or route.window_id ~= args.window_id then return {ok=false} end
    return {ok=remember(args.client_id, route)}
  end,
}

rex.action{
  name = "bridge_return",
  title = "Return to Bridge",
  run = function(ctx)
    if ctx.server or not valid(ctx.client_id, "client:") or (ctx.origin ~= "key" and ctx.origin ~= "palette") then
      error("Press Cmd+Shift+B on the device connected to Bridge.", 0)
    end
    local here = bridge(ctx.session_id, ctx.block_id)
    if here then
      if not remember(ctx.client_id, here) then error("Cannot remember this Bridge connection.", 0) end
      return {remembered=true}
    end
    local route = routes[ctx.client_id]
    local live = route and bridge(route.session_id, route.block_id)
    if not live or live.pid ~= route.pid or live.window_id ~= route.window_id then
      error("Open the intended Bridge pane first. There, press Cmd+Shift+B or choose Return to Bridge.", 0)
    end
    rex.client.queue("session.select", {session_id=route.session_id, window_id=route.window_id})
  end,
}

rex.bind("shift+cmd+b", "bridge_return")
