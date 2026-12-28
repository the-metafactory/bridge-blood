-- Only classify a short closing question block above an idle Claude or Codex prompt.
local function pending_questions(text)
  if type(text) ~= "string" or #text > 4096 then return false end
  local lines, indent, prompt, start, user = {}, {}, nil, 1, false
  for raw in text:gmatch("[^\r\n]+") do
    local line = raw:gsub("\194\160"," "):gsub("%s+"," "):gsub("^ ",""):gsub(" $",""):lower()
    if line ~= "" then
      if #lines >= 96 then return false end
      lines[#lines+1] = line
      indent[#lines] = #(raw:match("^ *"))
      if line:match("^❯") or line:match("^›") then prompt = #lines end
    end
  end
  if not prompt or prompt == 1 or #lines - prompt > 5 then return false end
  local function rule(s)
    return s:match("^────") and s:gsub("─","") == ""
  end
  -- Suggested input isn't part of the reply. Without a rule, a filled Claude
  -- prompt or a short Codex answer might already be the user's next turn.
  local input = lines[prompt]
  if input ~= "❯" and input ~= "›" and not rule(lines[prompt-1]) then
    if not input:match("^› ") or not lines[prompt+1] or not lines[prompt+1]:find("%% left") then return false end
  end
  for i=prompt+1,#lines do
    local s = lines[i]
    if s:match("^⏺") or s:match("^•") or s:match("^●") or s:match("^user:") then return false end
    if not rule(lines[prompt+1]) and not s:match("^%? ") and not s:match("^⏵")
        and not s:find("%% left") and not s:find("context") then return false end
  end
  local last = prompt-1
  while last > 0 and rule(lines[last]) do last = last-1 end
  -- Claude puts its /clear hint just above the input rule, sometimes right-aligned.
  if last > 0 and last < prompt-1 and input:match("^❯") then
    local count = lines[last]:match("^new task%? /clear to save ([%d.]+)[km]? tokens$")
    if count and (count:match("^%d+$") or count:match("^%d+%.%d+$")) then last = last-1 end
  end
  -- Restoration entries count as chrome only directly above the complete
  -- idle-compaction notice at the Claude prompt. Stop at any other output.
  local idle = '∷ compacted while idle, before the prompt cache expired · turn off with "idlecompaction": false in settings.json'
  if last > 0 and last == prompt-2 and input:match("^❯") and lines[last] == idle then
    last = last-1
    while last > 0 and (lines[last]:match("^⎿ referenced file .+$")
        or lines[last]:match("^⎿ skills restored %(.+%)$")) do
      last = last-1
    end
  end
  local fence = false
  for i=1,last do
    local s = lines[i]
    if s:find("```",1,true) or s:find("~~~",1,true) then fence = not fence end
    if s:match("^❯") or s:match("^›") then
      user, start = true, i+1
    elseif s:match("^⏺ ") or s:match("^• ") or s:match("^● ") then
      user, start = false, i
      lines[i] = s:gsub("^%S+ ","")
    end
  end
  if fence or user or last < start then return false end

  local standalone = false
  local heading, found, wrapped, explain = false, false, false, false
  for i=start,last do
    local s = lines[i]
    s = s:gsub("^#+ ",""):gsub("%*%*",""):gsub("^%- ","")
    if s:match("^```") or s:match("^~~~") or s:match("^>") or s:match("^example")
        or s:match("^previous questions") or s:match("^earlier questions") or s:find("transcript:")
        or s:match("^history") or s:match("^quoted") or s:find("already answered") then return false end
    if s:match("^questions? for you:?$") then
      heading, found, wrapped = true, false, false
    else
      local numbered = s:match("^q%d+[:.)] +") or s:match("^%d+[.)] +")
      if numbered then s = s:sub(#numbered+1) end
      local offer = s:match("^want me to %a")
      local direct = offer or s:match("^should i ") or s:match("^should we ") or s:match("^shall i ")
        or s:match("^would you ") or s:match("^do you ") or s:match("^can you ") or s:match("^could you ")
        or (heading and (s:match("^which ") or s:match("^what ") or s:match("^how ")))
      -- Without a heading or number, accept only a direct closing request.
      -- Never treat arbitrary "do you..." or punctuation in prose as a request.
      local asking = direct and not heading and not numbered and
        (offer or s:match("^should ") or s:match("^shall i ") or s:match("^would you like ")
        or s:match("^do you want ") or s:match("^do you prefer ")
        or ((s:match("^can you ") or s:match("^could you "))
          and not s:find(" you believe ") and not s:find(" you imagine ")))
      if asking and last-i <= 3 then
        local prev = i > start and lines[i-1] or ""
        if not (prev:find("example") or prev:find("asked:") or prev:match("^quote") or prev:match("^rhetorical")) then
          local tail = s
          if i < last then tail = tail .. "\n" .. table.concat(lines, "\n", i+1, last) end
          standalone = tail:match("^[^?]+%?$") ~= nil and not tail:find("answer:")
            and not tail:find("[.!:]\n") and not tail:find("\nnew task")
        end
      end
      if (heading or numbered) and direct then
        wrapped, explain = true, false
      elseif explain and not numbered and indent[i] > indent[i-1] and s:match("^[a-z]")
          and not (s:match("^answer") or s:match("^yes%f[%A]") or s:match("^no%f[%A]")
            or s:match("^updated%f[%A]") or s:match("^done%f[%A]")) then
        explain = false
      elseif numbered or not wrapped then
        found, wrapped = false, false
      end
      if wrapped and s:find("?",1,true) then
        local answer = s:match("%? *(.*)$")
        if answer:match("^yes%f[%A]") or answer:match("^no%f[%A]") or answer:match("^answer") then return false end
        found, wrapped, explain = true, false, #answer > 0 and #s >= 48 and not answer:match("[.?!]$")
      end
    end
  end
  return standalone or (found and not wrapped)
end

return pending_questions
