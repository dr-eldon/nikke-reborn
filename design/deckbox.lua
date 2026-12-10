local logo = require("nikke/logo")

local width = 2048
local height = 2048

local mask = image("../assets/images/DeckBox_Material_Mask.png")
local leather = image("../assets/images/designs/Leather_Mask.png")
local leather_low = image("../assets/images/designs/Leather_Mask_low.png")

mask:resize({ width = width, height = height, filter = "nearest" })
leather:resize({ width = width, height = height })
leather_low:resize({ width = width, height = height })

local front = mask:detect("#FF0000")()
local bottom = mask:detect("#0000FF")

local sides = mask:detect("#00FF00")
local left = sides()
local right = sides()

local top = mask:detect("#FFFF00")()

return {
	arguments = {
		"id",
		"skin",
		"variant",
		"animation",
		"time",
		"focus",
		"zoom",
		"offset_x",
		"offset_y",
		"color",
	},
	render = function(args)
		-- A2
		-- args = {
		-- 	id = "c811",
		-- 	variant = "sc",
		-- 	animation = "idle",
		-- 	time = 0,
		-- 	focus = "full-body",
		-- 	-- zoom = 1.1,
		-- 	-- offset_x = 40,
		-- 	-- offset_y = -20,
		-- 	color = "#444444",
		-- }
		-- Marciana
		-- args = {
		-- 	id = "c321",
		-- 	variant = "sc",
		-- 	animation = "idle",
		-- 	time = 3.7,
		-- 	focus = "full-body",
		-- 	zoom = 1.2,
		-- 	offset_x = 50,
		-- 	offset_y = -100,
		-- 	color = "#FFFFFF",
		-- }
		-- Naga
		-- args = {
		-- 	id = "c450",
		-- 	variant = "sc",
		-- 	animation = "idle",
		-- 	time = 3,
		-- 	focus = "half-body",
		-- 	zoom = 1.2,
		-- 	-- offset_x = 50,
		-- 	offset_y = -10,
		-- 	-- color = "#FFFFFF",
		-- 	color = "#544c99",
		-- }
		-- Crown
		-- args = {
		-- 	id = "c330",
		-- 	variant = "sc",
		-- 	animation = "idle",
		-- 	time = 0,
		-- 	focus = "full-body",
		-- 	zoom = 1.2,
		-- 	offset_y = 30,
		-- 	offset_x = 30,
		-- 	color = "#FFFFFF",
		-- }
		-- Makima
		-- args = {
		-- 	id = "c800",
		-- 	variant = "sc",
		-- 	animation = "main",
		-- 	time = 2.14,
		-- 	focus = "full-body",
		-- 	zoom = 1.03,
		-- 	offset_x = 80,
		-- 	offset_y = -110,
		-- }
		-- Dorothy
		-- args = {
		-- 	id = "c233_01",
		-- 	variant = "fb",
		-- 	animation = "think",
		-- 	time = 0,
		-- 	focus = "half-body",
		-- }
		-- Scarlet: Black Shadow
		-- args = {
		-- 	id = "c225",
		-- 	variant = "sc",
		-- 	animation = "skillcut_1",
		-- 	time = 2.45,
		-- 	focus = "full-body",
		-- 	offset_x = -80,
		-- 	offset_y = -5,
		-- 	color = "#222222",
		-- }
		-- Cinderella
		-- args = {
		-- 	id = "c511",
		-- 	variant = "sc",
		-- 	animation = "main",
		-- 	time = 3.1,
		-- 	focus = "full-body",
		-- 	zoom = 1.15,
		-- 	offset_x = -80,
		-- }
		-- Quency
		-- args = {
		-- 	id = "c403",
		-- 	variant = "sc",
		-- 	animation = "main",
		-- 	time = 2.8,
		-- 	focus = "full-body",
		-- 	zoom = 1.0,
		-- }
		-- Viper
		-- args = {
		-- 	id = "c112_02",
		-- 	variant = "sc",
		-- 	animation = "idle",
		-- 	time = 0,
		-- 	focus = "full-body",
		-- 	zoom = 1.08,
		-- 	offset_y = -35,
		-- 	color = "#333333",
		-- }
		-- Frima
		-- args = {
		-- 	id = "c142",
		-- 	variant = "sc",
		-- 	animation = "main",
		-- 	time = 3.0,
		-- 	focus = "full-body",
		-- 	zoom = 1.05,
		-- 	offset_x = 25,
		-- }

		local render = stream("nikke-viewer", {
			width = front.width,
			height = front.height,
			color_space = "srgb",
			alpha = "premultiplied",
			args = {
				"--stdout",
				"--variant",
				args.variant or "-",
				"--skin",
				args.skin or "-",
				"--animation",
				args.animation or "-",
				"--time",
				args.time or 0,
				"--zoom",
				args.zoom or 1,
				"--" .. (args.focus or "half-body"),
				"--offset-x",
				(args.offset_x or 0) * scale,
				"--offset-y",
				(args.offset_y or 0) * scale,
				args.id,
			},
		})()

		local tint

		if args.color == nil then
			tint = render:vivid_in(rectangle({ size = render.size })):to_oklch()
		else
			tint = color(args.color):to_oklch()
		end

		tint.c = tint.c * 1.3
		tint.a = 1.0

		if tint.l < 1.0 then
			tint.l = tint.l * 0.9
		end

		local material = blank({ width = width, height = height, color = tint })

		local darker = tint:clone()
		darker.l = darker.l * 0.5

		for region in bottom do
			material:fill(region, darker)
		end

		material:blend(render, { at = front })

		local fade = gradient(0):stop(0.0, tint:with_alpha(0)):stop(1.0, tint)

		material:fill(
			rectangle({ x = front.x, y = front.y, size = { front.width, 10 } }),
			fade
		)

		local shadow_h = gradient(90)
			:stop(0.0, color("#000000"):with_alpha(0.4))
			:stop(0.1, color("#000000"):with_alpha(0))
			:stop(0.9, color("#000000"):with_alpha(0))
			:stop(1.0, color("#000000"):with_alpha(0.4))

		local shadow_v = gradient(0)
			:stop(0.0, color("#000000"):with_alpha(0.3))
			:stop(0.05, color("#000000"):with_alpha(0))
			:stop(0.95, color("#000000"):with_alpha(0))
			:stop(1.0, color("#000000"):with_alpha(0.3))

		local cover = stream("nikke-viewer", {
			width = left.width,
			height = left.height,
			color_space = "srgb",
			alpha = "premultiplied",
			args = {
				"--stdout",
				"--variant",
				"cover",
				"--skin",
				args.skin or "-",
				"--time",
				0,
				"--full-body",
				args.id,
			},
		})()

		local monochrome = tint:clone()
		monochrome.c = math.min(monochrome.c, 0.07)

		cover:monochrome(monochrome)
		material:blend(cover, { at = left })

		material:fill(left, shadow_h)
		material:fill(left, shadow_v)

		local aim = stream("nikke-viewer", {
			width = right.width,
			height = right.height,
			color_space = "srgb",
			alpha = "premultiplied",
			args = {
				"--stdout",
				"--variant",
				"aim",
				"--skin",
				args.skin or "-",
				"--time",
				0,
				"--full-body",
				args.id,
			},
		})()

		aim:monochrome(monochrome)
		material:blend(aim, { at = right })

		material:fill(right, shadow_h)
		material:fill(right, shadow_v)

		logo.glowing(material, {
			width = top.width * 0.6,
			flat = true,
			position = function(width, height)
				return {
					top.x + (top.width - width) / 2,
					top.y + (top.height - height) / 2,
				}
			end,
		})

		if scale < 1.0 then
			material:blend(leather_low)
		else
			material:blend(leather)
		end

		yield(material)
	end,
}
