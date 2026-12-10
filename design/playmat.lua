local logo = require("nikke/logo")

local width = 2048
local height = 2048

local mask = image("../assets/images/PlayMat_Material_Mask.png")
mask:resize({ width = width, height = height, filter = "nearest" })

local rubber = image("../assets/images/designs/Rubber_Mask.png")
rubber:resize({ width = width, height = height, filter = "nearest" })

local art_region = mask:detect("#FF0000")()
local border = mask:detect("#00FF00")()

return {
	arguments = { "art", "offset" },
	render = function(args)
		local offset = args.offset or 0

		local base = blank({ width = width, height = height })
		base:blend(mask)

		local original = image("../assets/gallery/" .. args.art .. ".png")
		local art = original:clone()

		if art_region.width / art_region.height >= art.width / art.height then
			art:resize({ width = art_region.width })
		else
			art:resize({ height = art_region.height })
		end

		local cropped =
			blank({ width = art_region.width, height = art_region.height })

		local x = (art_region.width - art.width) / 2
		local y = (art_region.height - art.height) / 2 + offset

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

		color.l = color.l * 1.4
		base:fill(border, color)

		base:blend(rubber)
		base:blend(cropped, { at = art_region })

		local inset = 120

		logo.glowing(base, {
			width = art_region.height / 6,
			flat = true,
			position = function(width, height)
				return {
					art_region.x + art_region.width - width - inset,
					art_region.y + art_region.height - height - inset * 0.45,
				}
			end,
		})

		yield(base)
	end,
}
