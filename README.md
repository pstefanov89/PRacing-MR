# PRacing MR wheel models

3D models of sim racing steering wheels for [PRacing MR](https://github.com/pstefanov89/PRacing-MR), shared by the
people who use it. This branch holds only the models; the program is in [main](https://github.com/pstefanov89/PRacing-MR).

**Use a model:** in PRacing MR Studio open **Cockpit view → Wheel → Model → Wheel models...**, choose your wheel,
**Download**, then **Load** and **Save to game**.

**Share yours:** the same place, **Share my model...**. Studio sends the model in your game with a photo, brand, model
and description. It arrives as a pull request to this branch and appears for everyone after a check.

Please share only models you made yourself or may share. Files you bought or downloaded from someone else cannot be here.

## What is inside

Each model is a folder in `models/`:

| File | What it is |
|---|---|
| `model.json` | brand, model, description, author, size |
| `wheel.obj.gz` | the model in metres: x right, y up, z to the driver, the axis of the wheel at 0 |
| `photo.jpg` | a photo or a picture of the model |

`index.json` is the list Studio reads. It is written automatically after each merge; do not edit it by hand.

## License and names

The models are [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/): free for any use. The names of brands and
products belong to their owners and only say which wheel a model fits; this project is not connected with them. If
something here should not be public, open an issue and it will be removed.
