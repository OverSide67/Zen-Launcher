package main

import (
	"image/color"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/app"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/layout"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"
)

type zenTheme struct{}

func (zenTheme) Color(name fyne.ThemeColorName, variant fyne.ThemeVariant) color.Color {
	switch name {
	case theme.ColorNameBackground:
		return color.NRGBA{R: 17, G: 20, B: 19, A: 255}
	case theme.ColorNameForeground:
		return color.NRGBA{R: 235, G: 240, B: 237, A: 255}
	case theme.ColorNamePrimary:
		return color.NRGBA{R: 111, G: 220, B: 153, A: 255}
	case theme.ColorNameButton:
		return color.NRGBA{R: 35, G: 44, B: 39, A: 255}
	case theme.ColorNameInputBackground:
		return color.NRGBA{R: 27, G: 33, B: 30, A: 255}
	case theme.ColorNamePlaceHolder:
		return color.NRGBA{R: 130, G: 143, B: 135, A: 255}
	default:
		return theme.DefaultTheme().Color(name, variant)
	}
}

func (zenTheme) Font(style fyne.TextStyle) fyne.Resource {
	return theme.DefaultTheme().Font(style)
}

func (zenTheme) Icon(name fyne.ThemeIconName) fyne.Resource {
	return theme.DefaultTheme().Icon(name)
}

func (zenTheme) Size(name fyne.ThemeSizeName) float32 {
	return theme.DefaultTheme().Size(name)
}

func main() {
	application := app.NewWithID("dev.zenlauncher.app")
	application.Settings().SetTheme(zenTheme{})

	window := application.NewWindow("Zen Launcher")
	window.Resize(fyne.NewSize(1040, 680))
	window.SetMaster()

	username := widget.NewEntry()
	username.SetPlaceHolder("Enter your Minecraft nickname")

	version := widget.NewSelect([]string{
		"Latest release",
		"1.21.4",
		"1.20.1",
	}, func(string) {})
	version.SetSelected("Latest release")

	play := widget.NewButton("PLAY", func() {
		dialog.ShowInformation(
			"Zen Launcher",
			"This is an early interface preview. Minecraft installation and launch support are not connected yet.",
			window,
		)
	})
	play.Importance = widget.HighImportance

	brand := canvas.NewText("ZEN", color.NRGBA{R: 111, G: 220, B: 153, A: 255})
	brand.TextSize = 30
	brand.TextStyle = fyne.TextStyle{Bold: true}

	subtitle := canvas.NewText("MINECRAFT LAUNCHER", color.NRGBA{R: 142, G: 157, B: 148, A: 255})
	subtitle.TextSize = 10

	sidebar := container.NewVBox(
		container.NewPadded(container.NewVBox(brand, subtitle)),
		widget.NewSeparator(),
		widget.NewButton("⌂   Home", func() {}),
		widget.NewButton("▤   Installations", func() {
			dialog.ShowInformation("Installations", "Version management is coming in a future update.", window)
		}),
		widget.NewButton("⚙   Settings", func() {
			dialog.ShowInformation("Settings", "Launcher settings are coming in a future update.", window)
		}),
		layout.NewSpacer(),
		widget.NewLabel("ZEN LAUNCHER  •  ALPHA"),
	)
	sidebar.Resize(fyne.NewSize(220, 600))

	welcome := canvas.NewText("Your Minecraft, your way.", color.NRGBA{R: 238, G: 244, B: 240, A: 255})
	welcome.TextSize = 27
	welcome.TextStyle = fyne.TextStyle{Bold: true}

	description := widget.NewLabel("A calm, lightweight home for your Minecraft adventures.")
	description.Wrapping = fyne.TextWrapWord

	sectionTitle := canvas.NewText("GAME PROFILE", color.NRGBA{R: 111, G: 220, B: 153, A: 255})
	sectionTitle.TextSize = 11
	sectionTitle.TextStyle = fyne.TextStyle{Bold: true}

	profile := container.NewVBox(
		sectionTitle,
		widget.NewLabel("Player nickname"),
		username,
		widget.NewLabel("Minecraft version"),
		version,
		play,
	)

	preview := canvas.NewRectangle(color.NRGBA{R: 25, G: 34, B: 29, A: 255})
	preview.SetMinSize(fyne.NewSize(560, 190))
	previewTitle := canvas.NewText("READY FOR YOUR NEXT WORLD?", color.NRGBA{R: 185, G: 225, B: 197, A: 255})
	previewTitle.TextSize = 13
	previewTitle.TextStyle = fyne.TextStyle{Bold: true}
	previewText := widget.NewLabel("Choose a profile and get ready to play. More launcher features are on the way.")
	previewText.Wrapping = fyne.TextWrapWord
	previewCard := container.NewStack(
		preview,
		container.NewPadded(container.NewVBox(
			layout.NewSpacer(),
			previewTitle,
			previewText,
			layout.NewSpacer(),
		)),
	)
	previewCard.Resize(fyne.NewSize(600, 190))

	mainContent := container.NewVBox(
		welcome,
		description,
		widget.NewSeparator(),
		container.NewPadded(profile),
		previewCard,
	)
	mainContent = container.NewPadded(mainContent)

	window.SetContent(container.NewBorder(nil, nil, sidebar, nil, mainContent))
	window.ShowAndRun()
}
