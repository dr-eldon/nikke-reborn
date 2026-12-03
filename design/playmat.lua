local logo = require("nikke/logo")

local width = 2048
local height = 2048

local mask = image("../assets/images/PlayMat_Material_Mask.png")
mask:resize({ width = width, height = height, filter = "nearest" })

local rubber = image("../assets/images/designs/Rubber_Mask.png")
rubber:resize({ width = width, height = height, filter = "nearest" })

local art_region = mask:detect("#FF0000")()
local cap_side = mask:detect("#00FF00")()

local caps = mask:detect("#0000FF")
local cap_top = caps()
local cap_bottom = caps()

return {
	arguments = { "art", "offset" },
	render = function(args)
		local base = blank({ width = width, height = height })
		base:blend(mask)

		local art = image("../assets/gallery/" .. args.art .. ".png")

		if art.width <= art.height then
			art:resize({ width = art_region.width })
		else
			art:resize({ height = art_region.height })
		end

		local cropped =
			blank({ width = art_region.width, height = art_region.height })

		local x = (art_region.width - art.width) / 2
		local y = (art_region.height - art.height) / 2 + (args.offset or 0)

		cropped:blend(art, {
			at = rectangle({
				x = x,
				y = y,
				size = { art_region.width - x, art_region.height - y },
			}),
		})

		local color = cropped
			:vivid_in(rectangle({ size = { cropped.width, cropped.height } }))
			:to_oklch()

		color.l = color.l * 0.9

		base:fill(rectangle({ size = { base.width, base.height } }), color)

		base:fill(cap_side, color)

		local darker = color:clone()
		darker.l = darker.l * 0.5
		darker.a = 0.8

		base:fill(cap_top, darker)
		base:fill(cap_bottom, darker)

		base:fill(
			circle({
				radius = cap_top.width / 2 - 10,
				center = cap_top:center(),
			}),
			color
		)

		base:fill(
			circle({
				radius = cap_bottom.width / 2 - 10,
				center = cap_bottom:center(),
			}),
			color
		)

		base:blend(rubber)

		base:blend(cropped, {
			at = art_region,
		})

		local inset = 120

		logo.glowing(base, {
			width = art_region.height / 6,
			flat = true,
			position = function(width, height)
				return {
					art_region.x + art_region.width - width - inset,
					art_region.y + art_region.height - height - inset / 2,
				}
			end,
		})

		logo.glowing(base, {
			width = cap_top.width * 0.5,
			flat = true,
			position = function(width, height)
				return {
					cap_top.x + (cap_top.width - width) / 2,
					cap_top.y + (cap_top.height - height) / 2,
				}
			end,
		})

		yield(base)
	end,
}
