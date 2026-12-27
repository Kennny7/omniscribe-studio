import {
  Component,
  ElementRef,
  HostListener,
  input,
  signal,
  viewChild,
} from '@angular/core';

let nextTipId = 0;

/**
 * Accessible "?" circle toggletip using viewport-clamped fixed positioning.
 * Flips below the trigger when near the top of the screen (e.g. header bars)
 * and clamps horizontally so hints are never clipped by overflow containers or edges.
 */
@Component({
  selector: 'app-help-tip',
  template: `
    <span
      class="tip-wrap"
      (mouseenter)="showHover()"
      (mouseleave)="hideHover()"
      (keydown.escape)="close()"
    >
      <button
        #triggerBtn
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
          [style.top.px]="bubbleTop()"
          [style.left.px]="bubbleLeft()"
          [style.width.px]="bubbleWidth"
          (mouseenter)="keepOpen()"
          (mouseleave)="hideHover()"
          (click)="$event.stopPropagation()"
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
      margin-left: 0.28rem;
      flex-shrink: 0;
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
    .tip-trigger:focus-visible,
    .tip-trigger[aria-expanded='true'] {
      color: var(--accent);
      border-color: var(--accent);
      background: var(--accent-soft);
      outline: none;
    }
    .tip-bubble {
      position: fixed;
      max-width: calc(100vw - 24px);
      padding: 0.65rem 0.82rem;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--surface-elevated);
      color: var(--text-main);
      box-shadow: 0 14px 36px rgba(0, 0, 0, 0.42);
      z-index: 9999;
      font-size: 12px;
      line-height: 1.48;
      font-weight: 400;
      text-transform: none;
      letter-spacing: normal;
      white-space: normal;
      text-align: left;
      pointer-events: auto;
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
  readonly triggerBtn = viewChild<ElementRef<HTMLButtonElement>>('triggerBtn');
  readonly tipId = `help-tip-${++nextTipId}`;

  readonly bubbleWidth = 290;
  readonly isOpen = signal(false);
  readonly bubbleTop = signal(48);
  readonly bubbleLeft = signal(16);

  private pinned = false;
  private hideTimer?: ReturnType<typeof setTimeout>;

  private positionBubble(): void {
    const el = this.triggerBtn()?.nativeElement;
    if (!el || typeof window === 'undefined') return;
    const rect = el.getBoundingClientRect();
    const margin = 12;
    const gap = 8;
    const width = Math.min(this.bubbleWidth, window.innerWidth - margin * 2);
    const estHeight = 132;

    let left = rect.left + rect.width / 2 - width / 2;
    left = Math.max(margin, Math.min(left, window.innerWidth - width - margin));

    // Flip below trigger whenever there isn't enough room above (e.g. header bar).
    const preferBelow = rect.top < estHeight + margin + 12;
    let top = preferBelow ? rect.bottom + gap : rect.top - estHeight - gap;
    top = Math.max(margin, Math.min(top, window.innerHeight - estHeight - margin));

    this.bubbleLeft.set(Math.round(left));
    this.bubbleTop.set(Math.round(top));
  }

  toggle(event: MouseEvent): void {
    event.stopPropagation();
    this.pinned = !this.pinned;
    if (this.pinned) {
      this.positionBubble();
      this.isOpen.set(true);
    } else {
      this.isOpen.set(false);
    }
  }

  showHover(): void {
    if (this.hideTimer) clearTimeout(this.hideTimer);
    this.positionBubble();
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

  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent): void {
    if (!this.isOpen()) return;
    const el = this.triggerBtn()?.nativeElement;
    if (el && el.contains(event.target as Node)) return;
    this.close();
  }

  @HostListener('window:resize')
  @HostListener('window:scroll')
  onViewportChange(): void {
    if (this.isOpen()) {
      this.positionBubble();
    }
  }
}
