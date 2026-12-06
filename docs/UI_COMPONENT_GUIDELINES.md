# Tradely UI components

Use the existing terminal palette, typography, focus ring, borders and spacing. Use `Button`, `Field`, `Select`, `Dialog`, `DateField` and `Notice` for shared controls. Use the app’s tooltip pattern for additional context and give keyboard users the same access. Keep validation messages visible through the existing form error state. Portfolio confirmations continue through the application dialogs.

`Select` uses an accessible listbox in a portal, supports keyboard navigation, typeahead, Escape and outside-click dismissal, and repositions within the viewport. Add Interval uses the shared control and labels provider limitations. The chart displays local timestamps automatically and keeps its viewport keyboard and pointer interactions.

The application styles number inputs, checkbox and radio controls, range sliders, file input buttons, focus outlines and scrollbars through the shared stylesheet. Styled native semantics remain available under the custom presentation. Date entry uses the custom date field and dialog. The sync disclosure is a custom button and the waveform honors reduced motion. These patterns apply to controls rendered by Tradely.

Market Sync uses the shared SVG wave and conveys numerical progress through text and the progress bar. Pause off-screen and hidden motion, and retain readable static progress for reduced-motion users. Open Price Comparison uses a solid range segment, a proportional opening tick and plain text labels. Keep decorative geometry out of the accessibility tree.
