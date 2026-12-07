local logo = require("nikke/logo")

local width = 2048
local height = 2048

local mask = image("../assets/images/PlayMat_Material_Mask.png")
mask:resize({ width = width, height = height, filter = "nearest" })

local rubber = image("../assets/images/designs/Rubber_Mask.png")
rubber:resize({ width = width, height = height, filter = "nearest" })

local art_region = mask:detect("#FF0000")()
local front = mask:detect("#00FF00")()
local sides = mask:detect("#FFFF00")()

return {
	arguments = { "art", "offset", "box" },
	render = function(args)
		local offset = args.offset or 0
		local box = args.box or { offset = 0, scale = 1 }

		local base = blank({ width = width, height = height })
		base:blend(mask)

		local original = image("../assets/gallery/" .. args.art .. ".png")
		local art = original:clone()
		art:resize({ width = art_region.width })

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

		-- TODO: Shadows?

		base:blend(rubber)
		base:blend(cropped, { at = art_region })

		local front_art = original:clone()
		local front_scale = box.scale * front.width / cropped.height
		front_art:rotate(-90)
		front_art:resize({
			height = art_region.width * front_scale,
		})

		local front_cropped =
			blank({ width = front.width, height = front.height })

		local x = (front.width - front_art.height) / 2 + offset * front_scale
		local y = -box.offset - front_art.width / 2 + front.height / 2

		front_cropped:blend(front_art, {
			at = rectangle({
				x = x,
				y = y,
				size = {
					front.width - x,
					front.height - y,
				},
			}),
		})

		base:blend(front_cropped, { at = front })

		local side_art = original:clone()
		local front_scale = box.scale * sides.height / cropped.height
		side_art:resize({
			width = art_region.width * front_scale,
		})

		local side = blank({ width = sides.width / 2, height = sides.height })
		local side_scale = sides.height / front.width

		-- Right
		local x = (box.offset - front_art.height / 2 - front.height)
				* side_scale
			+ side.width / 2
			+ 22

		local y = (side.height - side_art.height) / 2 + offset * front_scale

		side:blend(side_art, {
			at = rectangle({
				x = x,
				y = y,
				size = { side.width - x, side.height - y },
			}),
		})

		base:blend(side, {
			at = rectangle({
				x = sides.x,
				y = sides.y,
				size = { sides.width / 2, sides.height },
			}),
		})

		-- Left
		local x = (box.offset - front_art.height / 2 + front.height)
				* side_scale
			+ side.width / 2
			- 18

		side:blend(side_art, {
			at = rectangle({
				x = x,
				y = y,
				size = { side.width - x, side.height - y },
			}),
		})

		base:blend(side, {
			at = rectangle({
				x = sides.x + sides.width / 2,
				y = sides.y,
				size = { sides.width / 2, sides.height },
			}),
		})

		-- TODO: Logos

		yield(base)
	end,
}
