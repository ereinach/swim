/* A2UI's own renderer, as the web app uses it (swim/web/a2ui.js): the protocol's processor and the basic catalog
   of v1.0 with its drawn components (@a2ui/web_core), and the <a2ui-surface> element that draws a surface (@a2ui/lit). */
import { MessageProcessor, basicCatalog, setMarkdownRenderer } from '@a2ui/web_core/v1_0';
import { A2uiSurface } from '@a2ui/lit/v0_9';

window.A2UI = { MessageProcessor, basicCatalog, setMarkdownRenderer, A2uiSurface };
