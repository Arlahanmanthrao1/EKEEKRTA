-- The bundled token_affiliation module updates the affiliation to member,
-- but leaves the occupant's prospective role unchanged for a member.
-- Normalize that role before Prosody broadcasts the room presence.
module:hook("muc-occupant-pre-join", function(event)
    local session, occupant, room = event.origin, event.occupant, event.room
    if session.auth_token and session.jitsi_meet_context_user
        and room:get_affiliation(occupant.bare_jid) == "member" then
        occupant.role = room:get_default_role("member")
    end
end, -3.75)

-- Check the same signed faculty permission on the conference-wide end command.
local end_component = "endconference." .. module:get_option_string("muc_mapper_domain_base")
module:context(end_component):hook("message/host", function(event)
    if not event.stanza:get_child("end_conference") then return end
    local session = event.origin
    local user = session and session.jitsi_meet_context_user
    if not (session and session.auth_token and user and user.affiliation == "owner") then
        module:log("info", "Rejected end-conference request without a signed faculty role")
        return true
    end
end, 100)
