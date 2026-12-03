# Hit range measured from the page code (2026-11-17)

Method: `scripts/probe_hit_range.js` cuts the page's own `touches` rule and `projHitRadius` out of `index.html` and sweeps a projectile around a unit in 0.5 px steps (x from -400 to 400, height from -60 to 320). The numbers below are what the game really judges.

| Target | Weapon | Half-width reached | Height reached above feet | Lowest point (negative = below feet) | Figure + radius: half / height | Check |
|---|---|---|---|---|---|---|
| skeleton | spear | 118.5 | 165.5 | -33.5 | 151.6 / 165.6 | matches the figure |
| skeleton | cannonball | 97.0 | 144.0 | -12.0 | 130.0 / 144.0 | matches the figure |
| skeleton | shuriken | 106.0 | 153.0 | -21.0 | 139.0 / 153.0 | matches the figure |
| skeleton | flame | 122.5 | 169.5 | -37.5 | 155.4 / 169.4 | matches the figure |
| skeleton | cross | 126.0 | 173.0 | -41.0 | 159.2 / 173.2 | matches the figure |
| skeleton | axe | 142.0 | 189.0 | -57.0 | 175.0 / 189.0 | matches the figure |
| skeleton | shield | 114.5 | 161.5 | -29.5 | 147.8 / 161.8 | matches the figure |
| reaper | spear | 97.5 | 205.5 | -31.5 | 97.6 / 205.6 | matches the figure |
| reaper | cannonball | 76.0 | 184.0 | -10.0 | 76.0 / 184.0 | matches the figure |
| reaper | shuriken | 85.0 | 193.0 | -19.0 | 85.0 / 193.0 | matches the figure |
| reaper | flame | 101.5 | 209.5 | -35.5 | 101.4 / 209.4 | matches the figure |
| reaper | cross | 105.0 | 213.0 | -39.0 | 105.2 / 213.2 | matches the figure |
| reaper | axe | 121.0 | 229.0 | -55.0 | 121.0 / 229.0 | matches the figure |
| reaper | shield | 93.5 | 201.5 | -27.5 | 93.8 / 201.8 | matches the figure |
| skeleton | wave | 105.0 | 144.0 | -12.0 | 105 / body | match |

