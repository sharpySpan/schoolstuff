-- ============================================================
-- server.lua  —  run this inside DeSmuME
-- Tools → Lua Scripting → New Lua Script Window → this file
-- ============================================================

local CMD_FILE   = "cmd.txt"
local READY_FILE = "ready.txt"

-- Key names MUST be lowercase to match what joypad.read() returns
local BUTTON_MAP = {
    A      = "A",
    B      = "B",
    X      = "X",
    Y      = "Y",
    UP     = "up",
    DOWN   = "down",
    LEFT   = "left",
    RIGHT  = "right",
    START  = "start",
    SELECT = "select",
    L      = "L",
    R      = "R",
}

local held = {}

local function trim(s)
    return s:match("^%s*(.-)%s*$")
end

local function write_ready()
    local f = io.open(READY_FILE, "w")
    if f then
        f:write("ready\n")
        f:close()
    end
end

local function drain_cmd_file()
    local f = io.open(CMD_FILE, "r")
    if not f then return {} end
    local lines = {}
    for line in f:lines() do
        local t = trim(line)
        if t ~= "" then
            table.insert(lines, t)
        end
    end
    f:close()
    local fc = io.open(CMD_FILE, "w")
    if fc then fc:close() end
    return lines
end

local function handle_line(line)
    local upper = line:upper()
    local cmd, btn = upper:match("^(%a+)%s+(%S+)$")
    if not cmd then return end

    local mapped = BUTTON_MAP[btn]
    if not mapped then
        print("[lua] unknown button: " .. btn)
        return
    end

    if cmd == "PRESS" then
        held[mapped] = true
        print("[lua] PRESS " .. btn .. " -> " .. mapped)
    elseif cmd == "RELEASE" then
        held[mapped] = nil
        print("[lua] RELEASE " .. btn .. " -> " .. mapped)
    end
end

-- ---- startup ------------------------------------------------------------
write_ready()
print("[lua] ready — polling " .. CMD_FILE)

-- ---- main loop ----------------------------------------------------------
while true do
    local lines = drain_cmd_file()
    for _, line in ipairs(lines) do
        handle_line(line)
    end

    -- Build state from held buttons
    local state = {
        A      = held["A"]      == true,
        B      = held["B"]      == true,
        X      = held["X"]      == true,
        Y      = held["Y"]      == true,
        up     = held["up"]     == true,
        down   = held["down"]   == true,
        left   = held["left"]   == true,
        right  = held["right"]  == true,
        start  = held["start"]  == true,
        select = held["select"] == true,
        L      = held["L"]      == true,
        R      = held["R"]      == true,
    }

    joypad.write(0, state)
    emu.frameadvance()
end