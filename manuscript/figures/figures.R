# Figures of the article, with ggplot2. The csv files come from make_data.py:
#
#     cd manuscript/figures && python3 make_data.py && Rscript figures.R

library(ggplot2)

pblue <- "#4477AA"; pcyan <- "#66CCEE"; pgreen <- "#228833"
pyellow <- "#CCBB44"; pred <- "#EE6677"; ppurple <- "#AA3377"
# Series take the colours always in this order: blue, red, yellow, green, purple (then cyan).
font <- "NimbusSan"  # the free version of Helvetica

fs <- 6.9  # every text in the figures has the size of the footnotes of the article (6.9 pt)
theme_set(theme_minimal(base_size = fs, base_family = font) + theme(
  axis.text = element_text(colour = "black", size = fs),
  axis.title = element_text(size = fs),
  strip.text = element_text(colour = "black", size = fs, hjust = 0, margin = margin(1, 0, 1, 0)),
  strip.clip = "off",
  panel.grid.minor = element_blank(),
  legend.position = "top", legend.title = element_blank(), legend.text = element_text(size = fs),
  legend.margin = margin(), plot.margin = margin(2, 2, 2, 2)))

save_figure <- function(name, plot, width, height) {
  ggsave(name, plot, device = "pdf", width = width, height = height, units = "mm", encoding = "WinAnsi")
  embedFonts(name, options = "-dPDFSETTINGS=/prepress")  # the journal asks for embedded fonts; needs Ghostscript
}

panels <- function(a, b) function(x) ifelse(x == "a", paste0("a   ", a), paste0("b   ", b))

# Fig. 5: use in each hour of a week ----------------------------------------------------------------
# a: the chat log has no dates (BurstGPT gives seconds from 0:00 of its first day, in local time); its first and last days are the
#    quietest in both logs, so we label the week from Sunday to Saturday, as the caption says.
# b: the research platform, hours from 9 December 2026, 18:00 UTC (a Wednesday); days are UTC days, with midnights 6 hours in.
library(patchwork)
week <- read.csv("week.csv")
day_plot <- function(values, title, breaks, labels, midnights) {
  ggplot(data.frame(hour = week$hour, value = values), aes(hour, value)) +
    geom_hline(yintercept = 1, linewidth = 0.4, linetype = "dashed") +
    geom_vline(xintercept = midnights, linewidth = 0.25, colour = "grey85") +
    geom_line(colour = pblue, linewidth = 0.5) +
    scale_x_continuous(NULL, breaks = breaks, labels = labels, limits = c(0, 168), expand = c(0, 0)) +
    scale_y_continuous("Use divided by the mean of the week", limits = c(0, 3.3), breaks = 0:3, expand = c(0, 0)) +
    labs(title = title) +
    theme(panel.grid.major.x = element_blank(), panel.grid.minor.x = element_blank(),
          plot.title = element_text(size = fs, hjust = 0, margin = margin(1, 0, 1, 0)), plot.title.position = "panel",
          plot.margin = margin(1, 8, 1, 2))
}
days <- c("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
fig_a <- day_plot(week$chat, "a   Use by people, the rhythm assumed for teaching: questions per hour to a chat service", seq(12, 156, 24), days, seq(24, 144, 24))
fig_b <- day_plot(week$research, "b   Use for research: tokens written per hour by a research platform",
                  c(seq(18, 138, 24), 159), c(days[c(5:7, 1:3)], "Wednesday"), seq(6, 150, 24))
fig1 <- fig_a / fig_b + plot_layout(axis_titles = "collect")
save_figure("Fig5.pdf", fig1, 117, 52)

# Fig. 6: cost per student by size of the university ----------------------------------------------
cost <- read.csv("cost_by_size.csv")
lines <- data.frame(students = cost$students, stack(cost[-1]))
ends <- lines[lines$students == max(lines$students), ]
ends$height <- ends$values * c(own = 0.85, provider = 0.95, shared = 1.2, commercial = 1.15, licence = 1)[as.character(ends$ind)]
names <- c(licence = "Campus licence", shared = "Shared service,\nsmall model",
           commercial = "Stronger commercial\nmodel, by API", provider = "Same medium model,\nfrom a provider",
           own = "Own hardware,\nmedium model")
fig2 <- ggplot(lines, aes(students, values, colour = ind, linewidth = ind)) +
  geom_line() +
  geom_text(aes(y = height, label = names[as.character(ind)]), ends, colour = "black", family = font, size = fs, size.unit = "pt",
            hjust = 0, lineheight = 0.95, nudge_x = 0.04) +
  scale_x_log10("Enrolled students", breaks = c(1000, 5000, 30000, 200000), labels = scales::comma, expand = c(0, 0)) +
  scale_y_log10("Euros per student and year", breaks = c(0.1, 1, 10, 100), labels = c("0.1", "1", "10", "100"),
                limits = c(0.1, 200), expand = c(0, 0)) +
  # the five options in the order of Section 3.3: own hardware, provider, shared service, commercial model, campus licence
  scale_colour_manual(values = c(own = pblue, provider = pred, shared = pyellow, commercial = pgreen, licence = ppurple)) +
  scale_linewidth_manual(values = c(own = 1, provider = 1, shared = 0.9, commercial = 0.6, licence = 0.6)) +
  coord_cartesian(clip = "off") +
  theme(legend.position = "none", plot.margin = margin(4, 74, 2, 2))
save_figure("Fig6.pdf", fig2, 100, 62)

# Fig. 7: use of own hardware and use needed to match a provider ----------------------------------
read_use <- function(panel, file) cbind(panel, read.csv(file))
use <- rbind(read_use("a", "use_medium.csv"), read_use("b", "use_large.csv"))
use$use <- factor(use$use, c("coding", "textbook", "tutor", "course"),
                  c("Coding agent", "GenAI tutor with material", "Intensive GenAI tutor", "Course assistant"))
groups <- c(students30000 = "30,000 students", students200000 = "200,000 students", needed = "Needed to match a provider")
points <- data.frame(use[c("panel", "use")], stack(use[names(groups)]))
points$group <- factor(groups[as.character(points$ind)], groups)
fig3 <- ggplot(points, aes(values, use)) +
  geom_segment(aes(x = students30000, xend = students200000), use, colour = pblue, linewidth = 0.8) +
  geom_point(aes(shape = group, colour = group, size = group), fill = "white", stroke = 0.9) +
  facet_wrap(~panel, labeller = as_labeller(panels("Medium model", "Large model"))) +
  scale_shape_manual(values = c(21, 16, 18)) +
  scale_colour_manual(values = c(pblue, pblue, pred)) +
  scale_size_manual(values = c(1.9, 2.4, 3.6)) +
  scale_x_continuous("Share of full speed in use over the year (%)", limits = c(0, 27.5), breaks = seq(0, 25, 5), expand = c(0.02, 0)) +
  ylab(NULL) +
  theme(panel.grid.major.y = element_blank(), panel.spacing = unit(5, "mm"), legend.location = "plot", legend.position = "bottom")
save_figure("Fig7.pdf", fig3, 165, 42)

# Fig. 8: what changes the cost most --------------------------------------------------------------
read_changes <- function(panel, file) {
  d <- read.csv(file)
  rbind(data.frame(panel, d[c("row", "label", "middle")], value = d$low, end = "With the first value in brackets"),
        data.frame(panel, d[c("row", "label", "middle")], value = d$high, end = "With the second value"))
}
changes <- rbind(read_changes("a", "sensitivity_small.csv"), read_changes("b", "sensitivity_large.csv"))
changes$label <- reorder(paste(changes$panel, changes$label), changes$row)
fig4 <- ggplot(changes, aes(y = label)) +
  geom_linerange(aes(xmin = pmin(middle, value), xmax = pmax(middle, value), colour = end), linewidth = 3.2) +
  geom_vline(aes(xintercept = middle), linewidth = 0.4) +
  facet_wrap(~panel, ncol = 1, scales = "free", labeller = as_labeller(panels("Course assistant, 30,000 students, medium model", "Intensive GenAI tutor, 200,000 students, large model"))) +
  scale_colour_manual(values = c(pblue, pred)) +
  scale_x_continuous("Euros per student and year", limits = c(0, NA), expand = expansion(c(0, 0.05))) +
  scale_y_discrete(NULL, labels = function(x) substring(x, 3)) +
  theme(panel.grid.major.y = element_blank(), panel.spacing = unit(3, "mm"), legend.location = "plot",
        legend.position = "bottom", plot.margin = margin(2, 8, 2, 2))
save_figure("Fig8.pdf", fig4, 115, 70)
