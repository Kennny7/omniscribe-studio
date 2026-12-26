import { Component, input, signal } from '@angular/core';

let nextTipId = 0;

/**
 * Accessible "?" circle toggletip button explaining any option clearly.
 * Follows modern-web-guidance toggletip rules: hover/focus preview, click opens
 * non-closing popover, Escape or outside click dismisses, never steals focus.
 */
@Component({
  selector: 'app-help-tip',
  template: `
    <span class="tip-wrap" (mouseenter)="showHover()" (mouseleave)="hideHover()" (keydown.escape)="close()">
      <button
        type="button"
        class="tip-trigger"
        [attr.aria-label]="'Help: ' + label()"
        [attr.aria-expanded]="isOpen()"
        [attr.aria-controls]="tipId"
        (click)="toggle($event)"
        (focus)="showHover()"
        (blur)="hideHover()"
      >
        ?
      </button>
      @if (isOpen()) {
        <div
          [id]="tipId"
          class="tip-bubble"
          role="tooltip"
          (mouseenter)="keepOpen()"
          (mouseleave)="hideHover()"
        >
          <strong class="tip-title">{{ label() }}</strong>
          <p class="tip-body">{{ text() }}</p>
        </div>
      }
    </span>
  `,
  styles: `
    .tip-wrap {
      position: relative;
      display: inline-flex;
      align-items: center;
      vertical-align: middle;
      margin-left: 0.32rem;
    }
    .tip-trigger {
      width: 16px;
      height: 16px;
      border-radius: 999px;
      border: 1px solid var(--border-strong);
      background: transparent;
      color: var(--text-muted);
      font-size: 10.5px;
      font-weight: 700;
      line-height: 1;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: help;
      padding: 0;
      transition: color 0.15s ease, border-color 0.15s ease, background-color 0.15s ease;
    }
    .tip-trigger:hover,
    .tip-trigger:focus-visible {
      color: var(--accent);
      border-color: var(--accent);
      background: var(--accent-soft);
      outline: none;
    }
    .tip-bubble {
      position: absolute;
      bottom: calc(100% + 8px);
      left: 50%;
      transform: translateX(-50%);
      width: 280px;
      max-width: min(320px, 80vw);
      padding: 0.65rem 0.8rem;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--surface-elevated);
      color: var(--text-main);
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35);
      z-index: 500;
      font-size: 12px;
      line-height: 1.45;
      font-weight: 400;
      text-transform: none;
      letter-spacing: normal;
      white-space: normal;
    }
    .tip-title {
      display: block;
      margin-bottom: 0.25rem;
      color: var(--accent);
      font-size: 11.5px;
      font-weight: 600;
    }
    .tip-body {
      margin: 0;
      color: var(--text-muted);
    }
  `,
})
export class HelpTipComponent {
  readonly label = input.required<string>();
  readonly text = input.required<string>();
  readonly tipId = `help-tip-${++nextTipId}`;

  readonly isOpen = signal(false);
  private pinned = false;
  private hideTimer?: ReturnType<typeof setTimeout>;

  toggle(event: MouseEvent): void {
    event.stopPropagation();
    this.pinned = !this.pinned;
    this.isOpen.set(this.pinned);
  }

  showHover(): void {
    if (this.hideTimer) clearTimeout(this.hideTimer);
    this.isOpen.set(true);
  }

  keepOpen(): void {
    if (this.hideTimer) clearTimeout(this.hideTimer);
  }

  hideHover(): void {
    if (this.pinned) return;
    this.hideTimer = setTimeout(() => this.isOpen.set(false), 140);
  }

  close(): void {
    this.pinned = false;
    this.isOpen.set(false);
  }
}
