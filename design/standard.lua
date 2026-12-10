local character = require("nikke.character")
local copyright = require("nikke.copyright")
local logo = require("nikke.logo")
local manufacturer = require("nikke.manufacturer")
local title = require("nikke.title")

local standard = {}
local width = 1640
local height = 2048
local cache = {}

local mask = image("../assets/images/designs/Card_Mask_Standard.png")
mask:resize({ width = width, height = height })

local mask_inverted =
	image("../assets/images/designs/Card_Mask_Standard_Inverted.png")
mask_inverted:resize({ width = width, height = height })

standard.arguments = {
	"id",
	"background",
	"manufacturer",
	"title",
	"subtitle",
	"variant",
	"skin",
	"animation",
	"time",
	"focus",
	"monochrome",
	"inverted",
}

function standard.render(args)
	if cache[args.background] == nil then
		local base =
			image("../assets/images/backgrounds/" .. args.background .. ".png")

		base:autocontrast()
		base:resize({ width = width, height = height, mode = "cover" })

		cache[args.background] = base
	end

	local base = cache[args.background]:clone()
	local variant = args.variant or "fb"
	local tint = character.accent(args.id, args.skin)

	if args.monochrome then
		local tint = character.accent(args.id, args.skin)
		tint.c = math.min(tint.c, 0.14)

		base:monochrome(tint)
	end

	if args.inverted then
		base:blend(mask_inverted)
	else
		base:blend(mask)
	end

	base:convert("srgb")

	local frames = stream("nikke-viewer", {
		width = base.width,
		height = base.height,
		color_space = "srgb",
		alpha = "premultiplied",
		args = {
			"--stdout",
			"--variant",
			variant,
			"--skin",
			args.skin or "-",
			"--animation",
			args.animation or "-",
			"--time",
			args.time or "-",
			"--" .. args.focus,
			args.id,
		},
	})

	logo.reset()
	copyright.reset()

	local i = 0

	for frame in frames do
		local output = base:clone()

		if args.manufacturer ~= nil then
			manufacturer.render(output, args.manufacturer, { x = -75, y = 75 })
		end

		if args.focus ~= "half-body" then
			do
				local title = text(args.title:upper(), {
					font = title.font,
					size = title.size(180, 6, args.title),
					weight = 700,
				})

				local title = affine.rotate(65)
					* affine.translate(90, -135)
					* title:to_path()

				if args.inverted then
					output:fill(title, "#000000")
				else
					output:fill(title, "#FFFFFF")
				end
			end

			if args.subtitle ~= nil then
				local subtitle = text(args.subtitle:upper(), {
					font = title.font,
					size = title.size(80, 17, args.subtitle, 45),
					weight = 700,
				})
				local bounds = subtitle.bounds

				local subtitle = affine.rotate(65)
					* affine.translate(500, 210 - bounds.height)
					* subtitle:to_path()

				if args.inverted then
					output:fill(subtitle, "#000000")
				else
					output:fill(subtitle, "#FFFFFF")
				end
			end
		end

		output:blend(frame)

		logo.render(output, { x = -75, y = -75 })
		copyright.render(output, { x = 50, y = height - 15 })

		if args.focus == "half-body" then
			title.render(output, {
				title = args.title,
				subtitle = args.subtitle,
				y = height * 0.72,
				tint = tint,
				inverted = args.inverted,
			})
		end

		yield(output)
	end
end

return standard
