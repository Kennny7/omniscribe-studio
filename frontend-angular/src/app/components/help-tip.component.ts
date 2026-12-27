import {
  Component,
  ElementRef,
  HostListener,
  computed,
  input,
  signal,
  viewChild,
} from '@angular/core';

let nextTipId = 0;

/**
 * Accessible "?" circle toggletip using viewport-clamped fixed positioning.
 * Supports newline / bullet-point formatting with a scrollable max-height cap
 * so long multi-point hints stay compact and never clip off-screen.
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
          <div class="tip-content">
            @for (item of lines(); track $index) {
              @if (item.bullet) {
                <div class="tip-bullet-row">
                  <span class="tip-dot" aria-hidden="true">•</span>
                  <span>{{ item.text }}</span>
                </div>
              } @else {
                <p class="tip-body">{{ item.text }}</p>
              }
            }
          </div>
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
      max-height: 220px;
      overflow-y: auto;
      padding: 0.65rem 0.85rem;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--surface-elevated);
      color: var(--text-main);
      box-shadow: 0 14px 36px rgba(0, 0, 0, 0.45);
      z-index: 9999;
      font-size: 12px;
      line-height: 1.48;
      font-weight: 400;
      text-transform: none;
      letter-spacing: normal;
      white-space: normal;
      text-align: left;
      pointer-events: auto;
      scrollbar-width: thin;
    }
    .tip-title {
      display: block;
      margin-bottom: 0.35rem;
      color: var(--accent);
      font-size: 11.5px;
      font-weight: 600;
    }
    .tip-content {
      display: flex;
      flex-direction: column;
      gap: 0.32rem;
    }
    .tip-body {
      margin: 0;
      color: var(--text-muted);
    }
    .tip-bullet-row {
      display: flex;
      align-items: flex-start;
      gap: 0.4rem;
      color: var(--text-muted);
    }
    .tip-dot {
      color: var(--accent);
      font-weight: 700;
      line-height: 1.35;
      flex-shrink: 0;
    }
  `,
})
export class HelpTipComponent {
  readonly label = input.required<string>();
  readonly text = input.required<string>();
  readonly triggerBtn = viewChild<ElementRef<HTMLButtonElement>>('triggerBtn');
  readonly tipId = `help-tip-${++nextTipId}`;

  readonly bubbleWidth = 320;
  readonly isOpen = signal(false);
  readonly bubbleTop = signal(48);
  readonly bubbleLeft = signal(16);

  readonly lines = computed(() =>
    this.text()
      .split('\n')
      .map((raw) => raw.trim())
      .filter(Boolean)
      .map((line) =>
        line.startsWith('- ') || line.startsWith('• ')
          ? { bullet: true, text: line.slice(2).trim() }
          : { bullet: false, text: line }
      )
  );

  private pinned = false;
  private hideTimer?: ReturnType<typeof setTimeout>;

  private positionBubble(): void {
    const el = this.triggerBtn()?.nativeElement;
    if (!el || typeof window === 'undefined') return;
    const rect = el.getBoundingClientRect();
    const margin = 12;
    const gap = 8;
    const width = Math.min(this.bubbleWidth, window.innerWidth - margin * 2);
    const estHeight = Math.min(220, Math.max(96, this.lines().length * 32 + 48));

    let left = rect.left + rect.width / 2 - width / 2;
    left = Math.max(margin, Math.min(left, window.innerWidth - width - margin));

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
    this.hideTimer = setTimeout(() => this.isOpen.set(false), 180);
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
