
HOME_VIEW = {
    "type": "home",
    "blocks": [
		{
			"type": "header",
			"text": {
				"type": "plain_text",
				"text": "Welcome to Spacebar!"
			}
		},
		{
			"type": "section",
			"text": {
				"type": "mrkdwn",
				"text": "Do you also want to go and explore Seoul?"
			}
		},
		{
			"type": "divider"
		},
		{
			"type": "container",
			"block_id": "who_am_i",
			"title": {
				"type": "plain_text",
				"text": "Who am I?"
			},
			"is_collapsible": True,
			"default_collapsed": True,
			"child_blocks": [
				{
					"type": "section",
					"text": {
						"type": "mrkdwn",
						"text": "I am a simple bot designed to help you and interact with you throughout the program. You can call me *Hambaba* or *Alien*."
					}
				}
			]
		},
		{
			"type": "container",
			"block_id": "which_ysws",
			"title": {
				"type": "plain_text",
				"text": "Which YSWS do I serve?"
			},
			"is_collapsible": True,
			"default_collapsed": True,
			"child_blocks": [
				{
					"type": "section",
					"text": {
						"type": "mrkdwn",
						"text": "I serve *#spacebar*. GO JOIN RIGHT NOW and I will see you in Seoul! :southkoreaparrot:"
					}
				}
			]
		},
		{
			"type": "container",
			"block_id": "hours_to_meet",
			"title": {
				"type": "plain_text",
				"text": "How many hours to meet me?"
			},
			"is_collapsible": True,
			"default_collapsed": True,
			"child_blocks": [
				{
					"type": "section",
					"text": {
						"type": "mrkdwn",
						"text": "You need to do *100 hours* to meet me in Seoul! :cat-woah:"
					}
				}
			]
		},
		{
			"type": "divider"
		},
		{
			"type": "header",
			"text": {
				"type": "plain_text",
				"text": "Explore Seoul"
			}
		},
		{
			"type": "section",
			"text": {
				"type": "mrkdwn",
				"text": "Here's a little preview of the city we're heading to!"
			}
		},
		{
			"type": "carousel",
			"block_id": "seoul_carousel",
			"elements": [
				{
					"type": "card",
					"block_id": "seoul_card_1",
					"title": {
						"type": "plain_text",
						"text": "Seoul 🇰🇷"
					},
					"subtitle": {
						"type": "plain_text",
						"text": "The city we're heading to!"
					},
					"hero_image": {
						"type": "image",
						"image_url": "https://images.unsplash.com/photo-1546874177-9e664107314e?w=800",
						"alt_text": "Seoul city skyline"
					}
				},
				{
					"type": "card",
					"block_id": "seoul_card_2",
					"title": {
						"type": "plain_text",
						"text": "Seoul at night"
					},
					"subtitle": {
						"type": "plain_text",
						"text": "The city never sleeps."
					},
					"hero_image": {
						"type": "image",
						"image_url": "https://images.unsplash.com/photo-1517154421773-0529f29ea451?w=800",
						"alt_text": "Seoul at night"
					}
				},
				{
					"type": "card",
					"block_id": "seoul_card_3",
					"title": {
						"type": "plain_text",
						"text": "Korean streets"
					},
					"subtitle": {
						"type": "plain_text",
						"text": "Explore the culture."
					},
					"hero_image": {
						"type": "image",
						"image_url": "https://images.unsplash.com/photo-1538485399081-7191377e8241?w=800",
						"alt_text": "Korean street"
					}
				}
			]
		}
	]
}