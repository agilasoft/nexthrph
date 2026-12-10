import click


def after_install() -> None:
	click.echo(
		"NextHR Philippines is installed. Migrate imports master data. "
		"Contribution grids and tax brackets are empty on purpose. "
		"Set the company currency to PHP, then run "
		"nexthrph.setup.install_for_company. See the app README."
	)
