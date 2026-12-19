-- Git status signs in the file list; the fetchers that feed them are in yazi.toml.
require("git"):setup {
	order = 1500,
}

-- user@host in the header, so a yazi on a dev box over ssh never passes for the local one.
Header:children_add(function()
	if ya.target_family() ~= "unix" then
		return ""
	end
	return ui.Span(ya.user_name() .. "@" .. ya.host_name() .. ":"):fg("blue")
end, 500, Header.LEFT)
