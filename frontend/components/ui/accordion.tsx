"use client";
import * as React from "react";
import * as A from "@radix-ui/react-accordion";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

export const Accordion = A.Root;

export const AccordionItem = React.forwardRef<
  React.ComponentRef<typeof A.Item>,
  React.ComponentPropsWithoutRef<typeof A.Item>
>(({ className, ...props }, ref) => <A.Item ref={ref} className={cn("border-b border-line", className)} {...props} />);
AccordionItem.displayName = "AccordionItem";

export const AccordionTrigger = React.forwardRef<
  React.ComponentRef<typeof A.Trigger>,
  React.ComponentPropsWithoutRef<typeof A.Trigger>
>(({ className, children, ...props }, ref) => (
  <A.Header className="flex">
    <A.Trigger
      ref={ref}
      className={cn(
        "flex flex-1 items-center justify-between gap-4 py-4 text-left text-sm font-medium transition-all hover:text-brand-light cursor-pointer [&[data-state=open]>svg]:rotate-180",
        className,
      )}
      {...props}
    >
      {children}
      <ChevronDown className="size-4 shrink-0 text-fg-muted transition-transform duration-200" />
    </A.Trigger>
  </A.Header>
));
AccordionTrigger.displayName = "AccordionTrigger";

export const AccordionContent = React.forwardRef<
  React.ComponentRef<typeof A.Content>,
  React.ComponentPropsWithoutRef<typeof A.Content>
>(({ className, children, ...props }, ref) => (
  <A.Content ref={ref} className="overflow-hidden text-sm text-fg-muted" {...props}>
    <div className={cn("pb-4 leading-relaxed", className)}>{children}</div>
  </A.Content>
));
AccordionContent.displayName = "AccordionContent";
